"""A tiny in-process MCP server for probing, in several deliberately different shapes.

Modes:

- ``dual``        2026-07-28 per request (headers validated, resultType, cache
                  hints, serverInfo) and the 2025-11-25 handshake; GET -> 405.
- ``legacy``      handshake only, like a 1.x SDK transport: modern requests get
                  a 400 whose body is not a recognised modern error.
- ``lax``         answers modern requests but validates no headers and omits
                  resultType and cache hints.
- ``modern``      2026-07-28 only; `initialize` is refused with -32022.

``token`` makes every MCP request require ``Authorization: Bearer <token>``;
the Protected Resource Metadata and authorization server metadata stay public.
``challenge=False`` answers 401 without ``WWW-Authenticate`` (the Alexa+ shape).
``delay`` adds seconds to every MCP response, for latency-budget tests.
``auth_get=True`` authenticates GET on /mcp too (auth before method): an
anonymous GET gets 401, a GET with the token gets 405.

Faults for the negotiation, pagination, schema and Server Card checks:
``tools`` replaces the tool list; ``page_size`` pages `tools/list` with
``nextCursor`` and ``page_scopes`` gives each page its own ``cacheScope``;
``any_version=True`` serves a protocol version nobody implements;
``unknown_status`` is the HTTP status for an unknown method (404 is right);
``sse=True`` answers modern requests as an SSE stream, with
``X-Accel-Buffering: no`` only when ``accel`` is true; ``card`` is served as
the Server Card at ``/mcp/server-card``.

Run standalone: ``python3 fake_mcp.py --mode dual --port 8765``
(``--any-version`` and ``--unknown-status N`` plant two of the faults).
"""

from __future__ import annotations

import argparse
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

TOOLS = [
    {
        "name": "search_books",
        "description": "Use this when a reader asks for books by title or author. Returns up to five matches.",
        "inputSchema": {
            "type": "object",
            "properties": {"query": {"type": "string"}, "limit": {"type": "integer", "maximum": 5}},
            "required": ["query"],
        },
    },
    {
        "name": "reserve_book",
        "description": "Use this to reserve one copy of a book for the reader.",
        "inputSchema": {"type": "object", "properties": {"isbn": {"type": "string"}}, "required": ["isbn"]},
    },
]


SUPPORTED = {"dual": ["2026-07-28", "2025-11-25"], "modern": ["2026-07-28"], "lax": ["2026-07-28"]}


def make_handler(
    mode: str,
    token: str | None,
    challenge: bool,
    delay: float,
    auth_get: bool = False,
    *,
    tools: list | None = None,
    page_size: int = 0,
    page_scopes: list | None = None,
    any_version: bool = False,
    unknown_status: int = 404,
    sse: bool = False,
    accel: bool = True,
    card: dict | None = None,
):
    listed = TOOLS if tools is None else tools

    class Handler(BaseHTTPRequestHandler):
        server_version = "fake-mcp/1"

        def log_message(self, *args):  # silence
            pass

        def _send(self, status: int, body: dict | None = None, headers: dict | None = None):
            data = json.dumps(body).encode() if body is not None else b""
            self.send_response(status)
            if body is not None:
                self.send_header("Content-Type", "application/json")
            for k, v in (headers or {}).items():
                self.send_header(k, v)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _result(self, body: dict):
            """A modern success: JSON, or one SSE event when the server was built with ``sse``."""
            if not sse:
                return self._send(200, body)
            data = f"event: message\ndata: {json.dumps(body)}\n\n".encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            if accel:
                self.send_header("X-Accel-Buffering", "no")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        @property
        def base(self) -> str:
            return f"http://{self.headers.get('Host')}"

        def do_GET(self):
            if self.path in ("/.well-known/oauth-protected-resource/mcp", "/.well-known/oauth-protected-resource"):
                return self._send(
                    200,
                    {
                        "resource": f"{self.base}/mcp",
                        "authorization_servers": [f"{self.base}/as"],
                        "scopes_supported": ["books.read"],
                        "bearer_methods_supported": ["header"],
                    },
                )
            if self.path == "/.well-known/oauth-authorization-server/as":
                return self._send(
                    200,
                    {
                        "issuer": f"{self.base}/as",
                        "authorization_endpoint": f"{self.base}/as/authorize",
                        "token_endpoint": f"{self.base}/as/token",
                        "code_challenge_methods_supported": ["S256"],
                        "grant_types_supported": ["authorization_code", "refresh_token"],
                        "registration_endpoint": f"{self.base}/as/register",
                    },
                )
            if self.path == "/mcp/server-card" and card is not None:
                return self._send(200, card)
            if self.path == "/mcp" and auth_get and token and self.headers.get("Authorization") != f"Bearer {token}":
                return self._send(401, {"error": "unauthorized"})
            if self.path == "/mcp":
                return self._send(
                    405,
                    {"jsonrpc": "2.0", "error": {"code": -32600, "message": "Method not allowed"}},
                    {"Allow": "POST"},
                )
            return self._send(404, {"error": "not found"})

        def do_POST(self):
            length = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(length)
            if delay:
                time.sleep(delay)
            if token and self.headers.get("Authorization") != f"Bearer {token}":
                hdrs = (
                    {
                        "WWW-Authenticate": f'Bearer resource_metadata="{self.base}/.well-known/oauth-protected-resource/mcp"'
                    }
                    if challenge
                    else {}
                )
                return self._send(401, {"error": "unauthorized"}, hdrs)
            try:
                msg = json.loads(raw)
            except ValueError:
                return self._send(400, {"jsonrpc": "2.0", "error": {"code": -32700, "message": "Parse error"}})
            method = msg.get("method")
            rid = msg.get("id")
            params = msg.get("params") or {}
            meta = params.get("_meta") or {}
            modern = "io.modelcontextprotocol/protocolVersion" in meta
            if rid is None:
                return self._send(202)
            if method == "initialize":
                if mode == "modern":
                    return self._send(
                        400,
                        {
                            "jsonrpc": "2.0",
                            "id": rid,
                            "error": {
                                "code": -32022,
                                "message": "Unsupported protocol version",
                                "data": {"supported": ["2026-07-28"], "requested": params.get("protocolVersion")},
                            },
                        },
                    )
                return self._send(
                    200,
                    {
                        "jsonrpc": "2.0",
                        "id": rid,
                        "result": {
                            "protocolVersion": params.get("protocolVersion", "2025-11-25"),
                            "capabilities": {"tools": {}},
                            "serverInfo": {"name": "fake", "version": "1"},
                        },
                    },
                )
            if not modern:
                if mode == "modern":
                    return self._send(
                        400, {"jsonrpc": "2.0", "id": rid, "error": {"code": -32602, "message": "missing _meta"}}
                    )
                if method == "tools/list":
                    return self._send(200, {"jsonrpc": "2.0", "id": rid, "result": {"tools": TOOLS}})
                return self._send(
                    404, {"jsonrpc": "2.0", "id": rid, "error": {"code": -32601, "message": "Method not found"}}
                )
            if mode == "legacy":
                return self._send(
                    400,
                    {
                        "jsonrpc": "2.0",
                        "id": None,
                        "error": {"code": -32000, "message": "Bad Request: Server not initialized"},
                    },
                )
            if mode != "lax":
                header_method = self.headers.get("Mcp-Method")
                if header_method != method:
                    return self._send(
                        400,
                        {
                            "jsonrpc": "2.0",
                            "id": rid,
                            "error": {
                                "code": -32020,
                                "message": f"Header mismatch: Mcp-Method {header_method!r} vs {method!r}",
                            },
                        },
                    )
                version = meta.get("io.modelcontextprotocol/protocolVersion")
                if version not in SUPPORTED[mode] and not any_version:
                    return self._send(
                        400,
                        {
                            "jsonrpc": "2.0",
                            "id": rid,
                            "error": {
                                "code": -32022,
                                "message": "Unsupported protocol version",
                                "data": {"supported": SUPPORTED[mode], "requested": version},
                            },
                        },
                    )
            extra = (
                {}
                if mode == "lax"
                else {
                    "resultType": "complete",
                    "ttlMs": 60000,
                    "cacheScope": "private",
                    "_meta": {"io.modelcontextprotocol/serverInfo": {"name": "fake", "version": "1"}},
                }
            )
            if method == "server/discover":
                result = {
                    "supportedVersions": ["2026-07-28", "2025-11-25"] if mode == "dual" else ["2026-07-28"],
                    "capabilities": {"tools": {}},
                    **extra,
                }
            elif method == "tools/list":
                result = {"tools": listed, **extra}
                if page_size:
                    start = int(params.get("cursor") or 0)
                    result["tools"] = listed[start : start + page_size]
                    if start + page_size < len(listed):
                        result["nextCursor"] = str(start + page_size)
                    if page_scopes:
                        result["cacheScope"] = page_scopes[min(start // page_size, len(page_scopes) - 1)]
            else:
                return self._send(
                    unknown_status,
                    {"jsonrpc": "2.0", "id": rid, "error": {"code": -32601, "message": "Method not found"}},
                )
            return self._result({"jsonrpc": "2.0", "id": rid, "result": result})

    return Handler


def serve(
    mode: str = "dual",
    *,
    token: str | None = None,
    challenge: bool = True,
    delay: float = 0.0,
    port: int = 0,
    auth_get: bool = False,
    **faults,
) -> tuple[ThreadingHTTPServer, str]:
    server = ThreadingHTTPServer(("127.0.0.1", port), make_handler(mode, token, challenge, delay, auth_get, **faults))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, f"http://127.0.0.1:{server.server_address[1]}/mcp"


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--mode", default="dual", choices=("dual", "legacy", "lax", "modern"))
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--token")
    ap.add_argument("--any-version", action="store_true", help="serve protocol versions nobody implements")
    ap.add_argument("--unknown-status", type=int, default=404, help="HTTP status for an unknown method")
    args = ap.parse_args()
    srv, url = serve(
        args.mode, token=args.token, port=args.port, any_version=args.any_version, unknown_status=args.unknown_status
    )
    print(url, flush=True)
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        srv.shutdown()
