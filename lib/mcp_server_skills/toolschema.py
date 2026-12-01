"""Checks on tool schemas and published documents that need no source code.

Three things are validated here, each from plain JSON values so the same code
serves the static review (which rebuilds the facts from source) and the live
probe (which reads them off `tools/list`):

- `x-mcp-header` annotations in an `inputSchema` — the constraints of
  2026-07-28 (basic/transports/streamable-http and server/tools): a non-empty
  HTTP token, unique without regard to case, only on `string`, `integer` or
  `boolean` properties, and only on properties reachable from the schema root
  through `properties` keys alone. A client on Streamable HTTP MUST drop a
  tool whose annotations break them, so a mistake here hides the tool;
- names that look like secrets, which the same pages say SHOULD NOT be
  mirrored into headers and form-mode elicitation MUST NOT ask for;
- a Server Card (ext-server-card `schema.ts`, `docs/discovery.md`) against
  what `server/discover` says live.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from . import SERVER_CARD_SCHEMA, X_MCP_HEADER, X_MCP_HEADER_TYPES

#: Parameter and field names that carry credentials. Pagination tokens
#: (`page_token`, `next_token`, `continuation_token`) are deliberately absent.
SECRET_NAME = re.compile(
    r"(?i)(pass(?:word|wd|phrase)|secret|api[_-]?key|access[_-]?token|refresh[_-]?token|id[_-]?token|"
    r"auth[_-]?token|bearer|authorization|credential|private[_-]?key|\bssn\b|card[_-]?number|\bcvv\b)"
)

#: Credential literals: a bearer value, a `--token` argument, a JWT.
SECRET_LITERAL = re.compile(
    r"(Bearer\s+[A-Za-z0-9._\-]{16,}|--token\s+['\"]?[A-Za-z0-9._\-]{16,}|"
    r"eyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,})"
)

#: RFC 9110 §5.6.2 `token`.
_TCHAR = re.compile(r"^[!#$%&'*+\-.^_`|~0-9A-Za-z]+$")


def looks_secret(name: str | None) -> bool:
    return bool(name and SECRET_NAME.search(name))


@dataclass(frozen=True)
class HeaderIssue:
    kind: str  # type | unreachable | name | duplicate | sensitive
    path: str  # dotted property path, e.g. "filter.region"
    message: str

    @property
    def invalidates(self) -> bool:
        """Whether a conforming Streamable HTTP client must drop the tool."""
        return self.kind != "sensitive"


def _walk(node: object, path: list[str], reachable: bool, out: list[tuple[list[str], dict, bool]]) -> None:
    if isinstance(node, dict):
        if X_MCP_HEADER in node:
            out.append((path, node, reachable))
        for key, value in node.items():
            if key == "properties" and isinstance(value, dict):
                for name, sub in value.items():
                    _walk(sub, path + [str(name)], reachable, out)
            elif key != X_MCP_HEADER:
                _walk(value, path + [f"<{key}>"], False, out)
    elif isinstance(node, list):
        for item in node:
            _walk(item, path, False, out)


def header_issues(schema: object) -> list[HeaderIssue]:
    """Every problem with the `x-mcp-header` annotations of one `inputSchema`."""
    found: list[tuple[list[str], dict, bool]] = []
    _walk(schema, [], True, found)
    issues: list[HeaderIssue] = []
    seen: dict[str, str] = {}
    for path, node, reachable in found:
        where = ".".join(path) or "(root)"
        value = node.get(X_MCP_HEADER)
        if not path:
            issues.append(HeaderIssue("unreachable", where, "the annotation sits on the schema root, not a property"))
            continue
        if not reachable:
            issues.append(
                HeaderIssue(
                    "unreachable",
                    where,
                    "the property is not reachable through `properties` "
                    "keys alone (it passes through items, composition, a condition or $ref)",
                )
            )
        kind = node.get("type")
        if kind not in X_MCP_HEADER_TYPES:
            issues.append(
                HeaderIssue(
                    "type",
                    where,
                    f"type {kind!r}; only {', '.join(X_MCP_HEADER_TYPES)} may be mirrored (`number` is not permitted)",
                )
            )
        if not isinstance(value, str) or not value or not _TCHAR.match(value):
            issues.append(HeaderIssue("name", where, f"header name {value!r} is not a non-empty HTTP token"))
        else:
            if value.lower() in seen:
                issues.append(
                    HeaderIssue(
                        "duplicate",
                        where,
                        f"header name {value!r} is also used by "
                        f"`{seen[value.lower()]}` (names are compared without regard to case)",
                    )
                )
            seen.setdefault(value.lower(), where)
        leaf = path[-1]
        if looks_secret(leaf) or (isinstance(value, str) and looks_secret(value)):
            issues.append(
                HeaderIssue(
                    "sensitive",
                    where,
                    "the name looks like a credential; header values are visible to network intermediaries",
                )
            )
    return issues


# -- Server Cards -------------------------------------------------------------


def card_shape_problems(card: object) -> list[str]:
    """What makes a document not a Server Card at all (required fields, schema URL)."""
    if not isinstance(card, dict):
        return ["the document is not a JSON object"]
    problems = []
    if card.get("$schema") != SERVER_CARD_SCHEMA:
        problems.append(f"`$schema` is {card.get('$schema')!r}, not {SERVER_CARD_SCHEMA}")
    for key in ("name", "version", "description"):
        if not isinstance(card.get(key), str) or not card.get(key):
            problems.append(f"`{key}` is missing")
    return problems


def card_contradictions(
    card: dict, *, endpoint: str, supported_versions: list[str], server_info: dict | None
) -> list[str]:
    """Where a card disagrees with the live `server/discover` result of `endpoint`."""
    out: list[str] = []
    info = server_info or {}
    if info.get("version") and card.get("version") and str(info["version"]) != str(card["version"]):
        out.append(f"card version {card['version']!r} but serverInfo.version {info['version']!r}")
    for key in ("title", "description"):
        if info.get(key) and card.get(key) and info[key] != card[key]:
            out.append(f"card {key} differs from serverInfo.{key}")
    remotes = [r for r in card.get("remotes") or [] if isinstance(r, dict)]
    mine = [r for r in remotes if str(r.get("url", "")).rstrip("/") == endpoint.rstrip("/")]
    if remotes and not mine and not any("{" in str(r.get("url", "")) for r in remotes):
        out.append(f"no `remotes[]` entry names this endpoint ({endpoint})")
    for remote in mine:
        if remote.get("type") not in (None, "streamable-http"):
            out.append(f"the remote for this endpoint is typed {remote.get('type')!r}, but it answered Streamable HTTP")
        claimed = remote.get("supportedProtocolVersions")
        if isinstance(claimed, list) and supported_versions:
            extra = sorted(set(map(str, claimed)) - set(supported_versions))
            if extra:
                out.append(
                    f"the card claims protocol version(s) {', '.join(extra)} that `server/discover` does not list"
                )
    return out


def card_credentials(card: object) -> list[str]:
    """Credential-looking values in a card: literals anywhere, and secret inputs given a fixed value."""
    out: list[str] = []

    def walk(node: object, path: str) -> None:
        if isinstance(node, dict):
            if node.get("isSecret") is True:
                for key in ("value", "default"):
                    fixed = node.get(key)
                    if isinstance(fixed, str) and fixed and "{" not in fixed:
                        out.append(f"{path or '(root)'}: a secret input carries a fixed `{key}`")
            for key, value in node.items():
                walk(value, f"{path}.{key}" if path else str(key))
        elif isinstance(node, list):
            for index, item in enumerate(node):
                walk(item, f"{path}[{index}]")
        elif isinstance(node, str) and SECRET_LITERAL.search(node):
            out.append(f"{path}: a credential literal")

    walk(card, "")
    return out
