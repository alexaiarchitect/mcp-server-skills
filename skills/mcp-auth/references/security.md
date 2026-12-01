# Security best practices that apply to a server

The specification's security best practices page describes attacks; this
maps the ones a *server* can cause or prevent to what to check, and to the
finding that covers it where one exists. Several have no finding because
they cannot be seen reliably in code: read for them.

## Token passthrough

**Attack.** The server accepts a token that was not issued for it, or
forwards the client's token to a downstream API. Downstream controls (rate
limits, audit, audience) are bypassed and the server becomes a way around them.

**Rule.** "MCP servers MUST NOT accept any tokens that were not explicitly
issued for the MCP server."

| Check | Id |
|---|---|
| audience / resource is validated on every token | AUT020 |
| the incoming `Authorization` value is not sent downstream | AUT021 |
| JWTs are verified, not merely decoded | AUT022 |

Downstream calls use the server's own credentials, or a token obtained for
the downstream service through a separate grant.

## Confused deputy (servers that proxy a third-party authorization server)

**When it applies.** The MCP server is itself an OAuth client of a
third-party service, uses one *static* client id there, and lets MCP clients
register dynamically. A consent cookie from an earlier flow lets an attacker's
client skip the user's consent at the third party.

**Rules for such a proxy.** It MUST obtain the user's consent per MCP client
before starting the third-party flow:

- keep a registry of approved `client_id` values per user, and check it first;
- show an MCP-level consent page that names the requesting client;
- protect consent cookies and bind the OAuth `state` to the consent decision.

A server that only validates tokens from one authorization server is not a
proxy and is not exposed. No finding detects this; `AUT030` (DCR in use)
together with a third-party OAuth client in the code is the cue to read for it.

## State handle hijacking

**Attack.** With no protocol sessions, state lives behind handles passed as
tool arguments (a basket id, a workflow id, a task id). Someone who obtains
or guesses a handle operates on another user's state.

**Rules.**

- Servers that implement authorization MUST verify every inbound request, and
  MUST NOT treat possession of a handle as authentication.
- Handles SHOULD be non-deterministic, from a secure random generator, and
  may expire.
- Handles SHOULD be bound server-side to the authenticated user (state keyed
  as `<user_id>:<handle>`, the user id taken from the verified token), and a
  handle presented by another principal rejected.

The same applies to `requestState` in multi round-trip requests, which the
client returns to the server: see `MCP072` and the mcp-review reference
`mrtr-and-headers.md`. `MCP010` flags the protocol sessions that handles
replace.

## Server-side request forgery (SSRF)

The specification's SSRF section is written for MCP *clients* that fetch
OAuth metadata URLs. It reaches a server in two ways:

- a server that acts as an MCP or OAuth client (a gateway, a proxy, or any
  server fetching a Client ID Metadata Document URL) is "a client deployed to
  a server" and MUST consider SSRF: require HTTPS outside loopback, block
  private and link-local ranges, and do not follow redirects blindly;
- any tool that fetches a URL taken from its arguments has the same exposure
  through the model. Validate the destination after DNS resolution, not the
  string.

No finding covers this; look for `fetch(` or an HTTP client call whose URL
comes from tool input or from a token or metadata document.

## Local servers and DNS rebinding

Servers MUST validate the `Origin` header on Streamable HTTP and answer an
invalid one with 403; a server meant for local use SHOULD bind 127.0.0.1
rather than all interfaces (MCP081).

## Elicitation and third-party credentials

Credentials for a third party MUST NOT pass through the MCP client: use
URL-mode elicitation, never a form (MCP073), and never a pre-authenticated
URL. Details are in the mcp-review reference `mrtr-and-headers.md`.

## Public metadata

Protected Resource Metadata, authorization server metadata and Server Cards
are fetched without a token. None may carry a secret (PRB071 for cards), and
`cacheScope: "public"` results are equally shareable (MCP032).

---

Sources: https://modelcontextprotocol.io/docs/2026-07-28/tutorials/security/security_best_practices
(Confused Deputy Problem, Token Passthrough, Server-Side Request Forgery,
State Handle Hijacking),
https://modelcontextprotocol.io/specification/2026-07-28/basic/authorization,
https://modelcontextprotocol.io/specification/2026-07-28/basic/transports/streamable-http,
https://modelcontextprotocol.io/specification/2026-07-28/client/elicitation
(page sources read from the specification repository on 2026-12-01).
