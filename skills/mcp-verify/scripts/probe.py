#!/usr/bin/env python3
"""Probe a live MCP endpoint for 2026-07-28 conformance, legacy reachability, auth and latency.

What it sends, in order (every request is read-only: discovery and listings;
no tool is ever called):

1. `server/discover` with the modern `_meta` envelope and headers — the
   result must carry `resultType`, `supportedVersions` (with the target),
   `capabilities`, `ttlMs` and `cacheScope`;
2. `tools/list` twice — `resultType`, cache hints, a stable order, an object
   `inputSchema` on every tool, valid `x-mcp-header` annotations and an object
   `outputSchema` where one is declared; further pages are followed through
   `nextCursor` (at most five) and must all carry the same `cacheScope`;
3. header validation — `tools/list` with a mismatched `Mcp-Method`, then with
   none: both must be refused with HTTP 400 and JSON-RPC -32020 (HeaderMismatch);
   then negotiation — a version no server implements must be refused with 400
   and -32022 listing `data.supported`, an unknown method with 404 and -32601;
4. with `--legacy`, the 2025-11-25 handshake: `initialize`, then `tools/list`
   on the negotiated version (and session, if the server mints one);
5. auth — the same listing without a token must be 401; the challenge should
   carry `resource_metadata`, and that Protected Resource Metadata must load;
6. latency — `--n` round trips per method, reported as p50 / p95 / max against
   `--budget-ms` (Alexa+ asks for under 500 ms round trip);
7. a GET on the endpoint (with the token, when one was given), which a
   2026-07-28 server answers with 405; an anonymous GET answered 401 is
   recorded as "auth before method", not as PRB051;
8. with `--server-card`, a GET of `<url>/server-card`: a card that is served
   must not contradict the live `server/discover` result or carry a
   credential. No card is not a finding (the extension is optional, Beta).

Under `--profile alexa` a bare 401 (no `WWW-Authenticate`, which the Alexa+
quickstart asks for) lowers PRB041 to a note that cites the ALX050 conflict.
`discovered.tool_names` lists what `tools/list` returned; `lint_alexa.py` and
`tools_lock.py` take this report with `--tools-from`. `discovered.requests_sent`
is the number of HTTP requests this run issued.

The `PRB0xx` findings: PRB00x reachability, PRB01x discover, negotiation and
legacy, PRB02x headers, PRB03x results, PRB04x auth, PRB05x latency and
transport, PRB06x listed tool schemas, PRB07x Server Card.

The token is read from `--token` or, better, `--token-env NAME`, and is never
printed. Only `urllib` is used; loopback URLs bypass any proxy.

    probe.py <url> [--token-env VAR | --token T] [--n 20] [--legacy] [--budget-ms 500]
             [--profile generic|alexa] [--target 2026-07-28] [--server-card] [--timeout 15]
             [--json] [--strict]

Exit codes: 0 no errors, 1 errors (or warnings under --strict), 2 unreachable,
3 inconclusive (the server wants a token and none was given).
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

sys.dont_write_bytecode = True  # a read-only plugin install must stay clean: no __pycache__
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "lib"))

from mcp_server_skills import (
    ALEXA_LATENCY_BUDGET_MS,
    ERROR_CODES,
    META_SERVER_INFO,
    RESULT_TYPES,
    SERVER_CARD_MEDIA_TYPE,
    SERVER_CARD_SUFFIX,
    SPEC_LEGACY,
    SPEC_TARGET,
    jsonrpc,
    toolschema,
)
from mcp_server_skills.auth_rules import well_known_prm_urls
from mcp_server_skills.cli import add_output, emit, fail, parser
from mcp_server_skills.jsonrpc import (
    LegacySession,
    Reply,
    get_json,
    http,
    modern_request,
    parse_www_authenticate,
    percentile,
)
from mcp_server_skills.report import EXIT_USAGE, GapReport, Option

HEADER_MISMATCH = ERROR_CODES["HeaderMismatch"]
UNSUPPORTED_VERSION = ERROR_CODES["UnsupportedProtocolVersion"]
#: A revision no server implements, to see how an unsupported one is refused.
IMPOSSIBLE_VERSION = "1999-01-01"
UNKNOWN_METHOD = "probe/no-such-method"
MAX_PAGES = 5


class Probe:
    def __init__(self, args, report: GapReport):
        self.args = args
        self.url = args.url
        self.token = args.token
        self.report = report
        self.checks: list[dict] = []
        self.samples: dict[str, list[float]] = {}
        self.errors: dict[str, int] = {}

    def check(self, name: str, ok: bool, detail: str = "") -> bool:
        self.checks.append({"check": name, "ok": ok, "detail": detail})
        return ok

    def sample(self, label: str, reply: Reply) -> None:
        if reply.error:
            self.errors[label] = self.errors.get(label, 0) + 1
        else:
            self.samples.setdefault(label, []).append(reply.elapsed_ms)

    def modern(self, method: str, params: dict | None = None, *, token: str | None | bool = True, **kw) -> Reply:
        tok = self.token if token is True else (token or None)
        return modern_request(
            self.url, method, params, token=tok, version=self.args.target, timeout=self.args.timeout, **kw
        )

    # -- checks ---------------------------------------------------------------
    def cacheable(self, label: str, result: dict) -> None:
        if result.get("resultType") is None:
            self.report.add("PRB030", f"{label} result has no resultType", path=self.url, locator=label)
        elif result.get("resultType") not in RESULT_TYPES:
            # The probe declares no extension, so an extension's value ("task") is as wrong here as a typo.
            self.report.add(
                "PRB030", f"{label} resultType is {result.get('resultType')!r}", path=self.url, locator=label
            )
        missing = [k for k in ("ttlMs", "cacheScope") if k not in result]
        bad_scope = result.get("cacheScope") not in (None, "public", "private")
        if missing or bad_scope:
            what = f"missing {', '.join(missing)}" if missing else f"cacheScope {result.get('cacheScope')!r}"
            self.report.add("PRB031", f"{label}: {what}", path=self.url, locator=label)
        self.check(
            f"{label} cache hints",
            not missing and not bad_scope,
            f"ttlMs={result.get('ttlMs')} cacheScope={result.get('cacheScope')}",
        )

    def discover(self) -> str:
        """Returns 'ok', 'auth' (401), 'absent' (not a modern server) or 'down'."""
        reply = self.modern("server/discover")
        self.sample("server/discover", reply)
        if reply.error:
            self.report.add("PRB001", f"{reply.error}", path=self.url)
            return "down"
        if reply.status == 401:
            self.check("server/discover", False, "401 (authorization required)")
            return "auth"
        result = reply.result
        if reply.status != 200 or result is None:
            err = reply.rpc_error or {}
            detail = f"HTTP {reply.status}" + (f", JSON-RPC {err.get('code')} {err.get('message', '')}" if err else "")
            self.report.add("PRB010", detail, path=self.url, locator="server/discover")
            self.check("server/discover", False, detail)
            return "absent"
        versions = result.get("supportedVersions") or []
        self.supported_versions = [str(v) for v in versions]
        self.server_info = (result.get("_meta") or {}).get(META_SERVER_INFO)
        self.check("server/discover", True, f"supportedVersions={versions}")
        if self.args.target not in versions or not isinstance(result.get("capabilities"), dict):
            self.report.add(
                "PRB011",
                f"supportedVersions={versions}, capabilities="
                f"{'present' if isinstance(result.get('capabilities'), dict) else 'missing'}",
                path=self.url,
                locator="server/discover",
            )
        self.cacheable("server/discover", result)
        if META_SERVER_INFO not in (result.get("_meta") or {}):
            self.report.add("PRB032", "server/discover result _meta has no serverInfo", path=self.url)
        if reply.sse:
            self.report.add("PRB052", "server/discover answered as an SSE stream", path=self.url)
        self.buffering(reply, "server/discover")
        return "ok"

    def buffering(self, reply: Reply, label: str) -> None:
        if (
            reply.sse
            and (reply.header("x-accel-buffering") or "").strip().lower() != "no"
            and not getattr(self, "_buffering_noted", False)
        ):
            self._buffering_noted = True
            self.report.add(
                "PRB054", f"{label} answered as SSE without `X-Accel-Buffering: no`", path=self.url, locator=label
            )

    def tools(self) -> None:
        first = self.modern("tools/list")
        self.sample("tools/list", first)
        result = first.result
        if result is None:
            self.check("tools/list", False, f"HTTP {first.status} {first.rpc_error or ''}".strip())
            return
        self.cacheable("tools/list", result)
        self.buffering(first, "tools/list")
        tools = list(result.get("tools") or [])
        first_page = [t.get("name") for t in tools]
        # Later pages: not sampled (latency is about the first round trip), capped, read-only.
        scopes = [result.get("cacheScope")]
        cursor, pages = result.get("nextCursor"), 1
        while cursor and pages < MAX_PAGES:
            page = self.modern("tools/list", {"cursor": cursor}).result
            if page is None:
                break
            pages += 1
            tools += page.get("tools") or []
            scopes.append(page.get("cacheScope"))
            cursor = page.get("nextCursor")
        self.pages, self.pages_truncated = pages, bool(cursor)
        if len(set(scopes)) > 1:
            self.report.add(
                "PRB035", f"cacheScope by page: {', '.join(map(repr, scopes))}", path=self.url, locator="tools/list"
            )
        if pages > 1:
            self.check("tools/list pages share a cacheScope", len(set(scopes)) == 1, f"{pages} page(s)")
        self.discovered_tools = [t.get("name") for t in tools]
        for tool in tools:
            self.tool_schema(tool)
        second = self.modern("tools/list")
        self.sample("tools/list", second)
        names2 = [t.get("name") for t in ((second.result or {}).get("tools") or [])]
        if second.result is not None and names2 != first_page:
            self.report.add("PRB033", "two consecutive tools/list calls returned different orders", path=self.url)
        self.check("tools/list", True, f"{len(tools)} tool(s)" + (f" over {pages} pages" if pages > 1 else ""))

    def tool_schema(self, tool: dict) -> None:
        name = tool.get("name")
        where = {"path": self.url, "locator": f"tool {name}"}
        schema = tool.get("inputSchema")
        if not isinstance(schema, dict) or schema.get("type") != "object":
            kind = type(schema).__name__ if not isinstance(schema, dict) else repr(schema.get("type"))
            self.report.add("PRB034", f"`{name}` inputSchema is {kind}", **where)
        for issue in toolschema.header_issues(schema):
            self.report.add(
                "PRB060" if issue.invalidates else "PRB061",
                f"`{name}` x-mcp-header on `{issue.path}`: {issue.message}",
                **where,
            )
        if "outputSchema" in tool and not isinstance(tool["outputSchema"], dict):
            self.report.add("PRB062", f"`{name}` outputSchema is {type(tool['outputSchema']).__name__}", **where)

    def headers(self) -> None:
        mismatch = self.modern("tools/list", header_overrides={"Mcp-Method": "prompts/list"})
        self._header_case("Mcp-Method mismatch", mismatch, "PRB020")
        missing = self.modern("tools/list", drop_headers=("Mcp-Method",))
        self._header_case("Mcp-Method missing", missing, "PRB021")

    def negotiation(self) -> None:
        """An unsupported version and an unknown method each have one correct refusal."""
        reply = modern_request(
            self.url, "server/discover", token=self.token, version=IMPOSSIBLE_VERSION, timeout=self.args.timeout
        )
        err = reply.rpc_error or {}
        supported = (err.get("data") or {}).get("supported") if isinstance(err.get("data"), dict) else None
        ok = reply.status == 400 and err.get("code") == UNSUPPORTED_VERSION and isinstance(supported, list)
        detail = (
            f"HTTP {reply.status}, JSON-RPC code {err.get('code')}, data.supported "
            f"{'present' if isinstance(supported, list) else 'missing'}"
        )
        if not self.check("unsupported protocol version", ok, "400 / -32022" if ok else detail):
            self.report.add(
                "PRB014",
                f"version {IMPOSSIBLE_VERSION}: {detail}"
                + (" (the request was served)" if reply.result is not None else ""),
                path=self.url,
                locator="MCP-Protocol-Version",
            )
        reply = self.modern(UNKNOWN_METHOD)
        code = (reply.rpc_error or {}).get("code")
        ok = reply.status == 404 and code == -32601
        if not self.check("unknown method", ok, "404 / -32601" if ok else f"HTTP {reply.status} code {code}"):
            self.report.add(
                "PRB053",
                f"`{UNKNOWN_METHOD}`: HTTP {reply.status}, JSON-RPC code {code}",
                path=self.url,
                locator="unknown method",
            )

    def server_card(self) -> dict:
        """GET `<url>/server-card`; a card that exists must agree with the live server."""
        card_url = self.url.rstrip("/") + SERVER_CARD_SUFFIX
        headers = {"Accept": f"{SERVER_CARD_MEDIA_TYPE}, application/json"}
        reply = http(card_url, headers=headers, timeout=self.args.timeout)
        info: dict = {"url": card_url, "status": reply.status or reply.error}
        card = None
        if reply.status == 200:
            try:
                card = json.loads(reply.body)
            except ValueError:
                card = None
        shape = toolschema.card_shape_problems(card) if reply.status == 200 else []
        if reply.status != 200 or shape:
            info["served"] = False
            if shape:
                info["not_a_card"] = shape
            self.check(
                "server card",
                True,
                f"none served (HTTP {reply.status or reply.error})"
                if reply.status != 200
                else "the document at /server-card is not a Server Card",
            )
            return info
        info["served"] = True
        info["media_type"] = reply.content_type.split(";")[0].strip()
        contradictions = toolschema.card_contradictions(
            card,
            endpoint=self.url,
            supported_versions=getattr(self, "supported_versions", []),
            server_info=getattr(self, "server_info", None),
        )
        if contradictions:
            self.report.add("PRB070", "; ".join(contradictions), path=card_url, locator="server card")
        secrets = toolschema.card_credentials(card)
        if secrets:
            self.report.add("PRB071", "; ".join(secrets[:5]), path=card_url, locator="server card")
        self.check(
            "server card",
            not contradictions and not secrets,
            f"{len(contradictions)} contradiction(s), {len(secrets)} credential(s)",
        )
        return info

    def _header_case(self, label: str, reply: Reply, accepted_id: str) -> None:
        code = (reply.rpc_error or {}).get("code")
        if reply.result is not None and reply.status < 400:
            self.report.add(accepted_id, f"{label}: HTTP {reply.status} with a result", path=self.url, locator=label)
            self.check(label, False, f"accepted (HTTP {reply.status})")
        elif reply.status != 400 or code != HEADER_MISMATCH:
            self.report.add(
                "PRB022", f"{label}: HTTP {reply.status}, JSON-RPC code {code}", path=self.url, locator=label
            )
            self.check(label, False, f"HTTP {reply.status} code {code}")
        else:
            self.check(label, True, "400 / -32020")

    def legacy(self) -> bool:
        session = LegacySession(self.url, token=self.token, version=self.args.legacy_version, timeout=self.args.timeout)
        init = session.initialize()
        self.sample("initialize (legacy)", init)
        if init.result is None or not init.result.get("protocolVersion"):
            err = init.rpc_error or {}
            detail = f"HTTP {init.status}" + (f", JSON-RPC {err.get('code')} {err.get('message', '')}" if err else "")
            self.report.add("PRB012", detail, path=self.url, locator="initialize")
            self.check("legacy initialize", False, detail)
            return False
        self.check(
            "legacy initialize",
            True,
            f"protocolVersion={session.negotiated}" + (", session minted" if session.session_id else ", no session"),
        )
        listing = session.request("tools/list")
        self.sample("tools/list (legacy)", listing)
        if listing.result is None:
            self.report.add(
                "PRB013",
                f"HTTP {listing.status} {listing.rpc_error or ''}".strip(),
                path=self.url,
                locator="tools/list (legacy)",
            )
            self.check("legacy tools/list", False, f"HTTP {listing.status}")
            return False
        self.check("legacy tools/list", True, f"{len(listing.result.get('tools') or [])} tool(s)")
        if not getattr(self, "discovered_tools", None):
            self.discovered_tools = [t.get("name") for t in (listing.result.get("tools") or [])]
        self.legacy_session = session
        return True

    def auth(self, discover_state: str) -> dict:
        info: dict = {}
        if not self.token and discover_state != "auth":
            info["required"] = "no (anonymous requests were served)"
            return info
        anon = self.modern("tools/list", token=None)
        info["unauthenticated_status"] = anon.status
        if anon.status != 401:
            if self.token:
                self.report.add("PRB040", f"tools/list without a token: HTTP {anon.status}", path=self.url)
            return info
        challenge = anon.header("www-authenticate")
        info["www_authenticate"] = bool(challenge)
        params = parse_www_authenticate(challenge)
        prm_url = params.get("resource_metadata")
        if not prm_url:
            if self.args.profile == "alexa" and not challenge:
                # The Alexa+ quickstart asks for exactly this: 401 *without* WWW-Authenticate.
                # The MCP spec wants the challenge; that conflict is ALX050, not a probe defect.
                self.report.add(
                    "PRB041",
                    "401 without WWW-Authenticate, as the Alexa+ quickstart requires; the MCP "
                    "authorization spec wants a resource_metadata challenge (the ALX050 conflict: "
                    "confirm in the simulator which one account linking accepts)",
                    severity="info",
                    path=self.url,
                    locator="alexa profile",
                )
                info["alexa_bare_401"] = True
            else:
                self.report.add(
                    "PRB041",
                    "401 without a resource_metadata challenge"
                    + (" (no WWW-Authenticate at all)" if not challenge else ""),
                    path=self.url,
                )
        candidates = [prm_url] if prm_url else well_known_prm_urls(self.url)
        prm = None
        for candidate in candidates:
            prm, _ = get_json(candidate, timeout=self.args.timeout)
            if prm is not None:
                info["prm_url"] = candidate
                break
        if prm is None or not prm.get("resource") or not prm.get("authorization_servers"):
            self.report.add("PRB042", f"tried {', '.join(candidates)}", path=self.url)
            info["prm_ok"] = False
        else:
            info["prm_ok"] = True
            info["authorization_servers"] = prm.get("authorization_servers")
        return info

    def latency(self, modern_ok: bool, legacy_ok: bool) -> dict:
        n = max(1, self.args.n)
        for _ in range(n):
            if modern_ok:
                self.sample("server/discover", self.modern("server/discover"))
                self.sample("tools/list", self.modern("tools/list"))
            if legacy_ok:
                self.sample("tools/list (legacy)", self.legacy_session.request("tools/list"))
        out = {}
        for label, values in self.samples.items():
            out[label] = {
                "n": len(values),
                "p50_ms": round(percentile(values, 50) or 0, 1),
                "p95_ms": round(percentile(values, 95) or 0, 1),
                "max_ms": round(max(values), 1) if values else None,
                "errors": self.errors.get(label, 0),
            }
            p95 = out[label]["p95_ms"]
            if values and p95 > self.args.budget_ms:
                self.report.add(
                    "PRB050",
                    f"{label}: p95 {p95} ms > budget {self.args.budget_ms} ms",
                    severity="error" if self.args.profile == "alexa" else None,
                    path=self.url,
                    locator=label,
                )
        return out


def main(argv: list[str] | None = None) -> int:
    p = parser(__doc__)
    p.add_argument("url", help="the MCP endpoint, e.g. https://mcp.example.com/mcp")
    p.add_argument("--token", help="bearer token (prefer --token-env)")
    p.add_argument("--token-env", help="read the bearer token from this environment variable")
    p.add_argument("--n", type=int, default=20, help="round trips per method for latency (default 20)")
    p.add_argument("--legacy", action="store_true", help="also probe the 2025-11-25 initialize handshake")
    p.add_argument("--legacy-version", default=SPEC_LEGACY, help=f"legacy revision to offer (default {SPEC_LEGACY})")
    p.add_argument(
        "--budget-ms",
        type=float,
        default=ALEXA_LATENCY_BUDGET_MS,
        help=f"p95 latency budget in ms (default {ALEXA_LATENCY_BUDGET_MS}, the Alexa+ figure)",
    )
    p.add_argument(
        "--profile",
        choices=("generic", "alexa"),
        default="generic",
        help="alexa makes the latency budget an error and implies --legacy",
    )
    p.add_argument("--target", default=SPEC_TARGET, help=f"modern revision to request (default {SPEC_TARGET})")
    p.add_argument(
        "--server-card",
        action="store_true",
        help="also GET <url>/server-card and compare a served card with server/discover",
    )
    p.add_argument("--timeout", type=float, default=15.0)
    add_output(p)
    args = p.parse_args(argv)
    if args.token_env:
        args.token = os.environ.get(args.token_env)
        if not args.token:
            return fail(f"${args.token_env} is empty")
    if args.profile == "alexa":
        args.legacy = True
    if not args.url.startswith(("http://", "https://")):
        return fail("the URL must start with http:// or https://")

    report = GapReport(subject=args.url, skill="mcp-verify")
    probe = Probe(args, report)
    sent_before = jsonrpc.requests_sent()
    state = probe.discover()
    if state == "down":
        report.discovered = {"url": args.url, "reachable": False}
        return emit(report, args, code=EXIT_USAGE)
    modern_ok = state == "ok"
    probe.discovered_tools = []
    if modern_ok:
        probe.tools()
        probe.headers()
        probe.negotiation()
    legacy_ok = probe.legacy() if args.legacy else False
    auth = probe.auth(state)
    inconclusive = state == "auth" and not args.token
    latency = probe.latency(modern_ok, legacy_ok) if (modern_ok or legacy_ok) else {}
    # The GET check measures transport behaviour, so it carries the token when one
    # was given; an auth-everything server answers an anonymous GET with 401
    # before it looks at the method, which is its own outcome, not PRB051.
    get_headers = {"Accept": "text/event-stream"}
    if args.token:
        get_headers["Authorization"] = f"Bearer {args.token}"
    get = http(args.url, headers=get_headers, timeout=args.timeout)
    if get.status == 405:
        probe.check("GET on the endpoint", True, "405" + (" (with the token)" if args.token else ""))
    elif get.status == 401 and not args.token:
        probe.check("GET on the endpoint", True, "401 (auth before method; pass --token-env to see the method check)")
    else:
        probe.check("GET on the endpoint", False, f"HTTP {get.status or get.error}")
        report.add(
            "PRB051",
            f"GET answered with HTTP {get.status or get.error}" + (" (with the token)" if args.token else ""),
            path=args.url,
        )
    card = probe.server_card() if args.server_card and modern_ok else None
    era = (
        "dual"
        if modern_ok and legacy_ok
        else "stateless"
        if modern_ok and args.legacy
        else "modern"
        if modern_ok
        else "handshake"
        if legacy_ok
        else "unknown"
    )
    report.discovered = {
        "url": args.url,
        "target": args.target,
        "profile": args.profile,
        "era": era,
        "tools": len(probe.discovered_tools),
        "tool_names": list(probe.discovered_tools),
        "checks": probe.checks,
        "auth": auth,
        "latency": latency,
        "budget_ms": args.budget_ms,
        "pages": getattr(probe, "pages", 0),
        "pages_truncated": getattr(probe, "pages_truncated", False),
        "requests_sent": jsonrpc.requests_sent() - sent_before,
    }
    if card is not None:
        report.discovered["server_card"] = card
    if inconclusive:
        report.discovered["note"] = "the endpoint requires a token; pass --token-env to run the modern checks"
    report.add_option(
        Option(
            "1",
            "Fix what failed in the server code",
            skill="/mcp-server:mcp-migrate",
            cost="write",
            recommended=report.has_errors(),
        )
    )
    report.add_option(
        Option(
            "2",
            "Run this probe after every deploy",
            skill="/mcp-server:mcp-ci",
            cost="write",
            writes=[".github/workflows/mcp-conformance.yml"],
        )
    )
    report.add_option(
        Option(
            "3",
            "Feed the latency into the Alexa+ overlay",
            skill="/mcp-server:mcp-alexa",
            cost="free",
            runs=["lint_alexa.py --probe-report probe.json"],
        )
    )
    return emit(report, args, inconclusive=inconclusive)


if __name__ == "__main__":
    raise SystemExit(main())
