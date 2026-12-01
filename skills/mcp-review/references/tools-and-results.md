# Tools, results and the request utilities under 2026-07-28

What a server owes on each `tools/list` and `tools/call`, and on the utilities
that ride along with a request. Rules with an id are checked by
`lint_server.py` (`MCP`) or `probe.py` (`PRB`); the rest are for reading the
code against. Changes relative to 2025-11-25 are in
[spec-2026-07-28.md](spec-2026-07-28.md).

## Tool definitions

| Field | Rule | Id |
|---|---|---|
| `name` | SHOULD be 1-128 characters from `A-Z a-z 0-9 _ - .`, case-sensitive, unique within the server | MCP064, MCP065 |
| `title` | optional display name; `name` stays the identifier the model calls | — |
| `description` | optional in the schema, but it is what the model routes on | MCP066 |
| `icons` | optional, for user interfaces | — |
| `inputSchema` | MUST be a JSON Schema object, never `null`; JSON Schema 2020-12 unless `$schema` says otherwise. For no parameters, `{ "type": "object", "additionalProperties": false }` is recommended | MCP060, PRB034 |
| `outputSchema` | optional JSON Schema object for `structuredContent` | PRB062 |
| `annotations` | behaviour hints. Clients MUST treat them as untrusted unless the server is trusted, so they are not a security control | — |

`tools/list` MUST NOT vary per connection. It MAY vary by authorization; a
list that does must be `cacheScope: "private"` (MCP063). Servers SHOULD return
it in the same order every time (MCP062, PRB033).

## Results

- **Structured content.** `structuredContent` may be any JSON value. When the
  tool declares an `outputSchema`, the server MUST return structured results
  that conform to it (MCP033 flags an inline handler that returns only
  `content`). For older clients, a tool that returns structured content
  SHOULD also return the serialized JSON in a text block.
- **Resource links.** A tool MAY return `{ "type": "resource_link", "uri", "name", ... }`
  instead of embedding the data. A server that returns embedded resources
  SHOULD implement the `resources` capability.
- **Errors.** Input validation and business failures are *tool execution
  errors*: a normal result with `isError: true`, so the model can read the
  message and correct itself. Protocol errors (unknown tool, malformed
  request) are JSON-RPC errors; an unknown tool is -32602.
- **`resultType`.** `complete`, or `input_required` for an MRTR interim
  result (see [mrtr-and-headers.md](mrtr-and-headers.md)). `task` exists only
  under the tasks extension ([extensions.md](extensions.md)).

## State across calls: handles

There is no protocol session, so a server that needs state across calls (a
basket, a browser context, a transaction) returns an explicit handle from a
creation tool and takes it back as an argument. The specification's guidance:

| Concern | What to do |
|---|---|
| Authorization | on an authenticated server a handle is a name, not a capability: check the caller against it on every call. Possession of a handle MUST NOT be treated as authentication |
| Entropy | generate handles with a secure random source; on an unauthenticated server the handle is the bearer secret, so give it a bounded lifetime |
| Binding | SHOULD key stored state by the verified user and the handle (`<user_id>:<handle>`), and reject a handle presented by anyone else |
| Opacity | do not encode internal structure a caller could parse or guess |
| Lifetime | state the retention policy in the creation tool's description, where the model can see it |
| Expiry | an expired or unknown handle is a tool execution error that says so |

MCP010 flags protocol sessions; replacing them with handles is the migration.

## Caching

Results of `server/discover`, the four list methods and `resources/read` carry
`ttlMs` (MUST be >= 0) and `cacheScope` (MCP031, PRB031).

- `"private"` results may be reused only for the same authorization context.
- `"public"` results may be shared between callers even when the endpoint is
  authenticated, so use it only for data that is the same for everyone (MCP032).
- Every page of one list MUST carry the same `cacheScope` (PRB035).
- `cacheScope` is a caching hint. Servers MUST apply per-primitive access
  control and MUST NOT rely on `cacheScope` alone.
- Requests carrying `inputResponses` or `requestState` MUST NOT be cached.

## Utilities

| Utility | Server rule |
|---|---|
| Pagination | the server chooses the page size; cursors are opaque and SHOULD be stable; an invalid cursor SHOULD be -32602. An empty-string cursor is a valid cursor |
| Completions | declare the `completions` capability before answering `completion/complete`; at most 100 values per response |
| Progress | only for a request that sent `_meta.progressToken`; `progress` MUST increase with each notification; notifications MUST stop once the request completes, and travel only on that request's response stream |
| Cancellation | on Streamable HTTP the client closing the response stream *is* the cancellation, and the server MUST treat a disconnect that way. `notifications/cancelled` from a client is the stdio mechanism. A server sends `notifications/cancelled` only when it tears down a `subscriptions/listen` stream |
| Logging | Deprecated (MCP040). `notifications/message` only for requests that carried `io.modelcontextprotocol/logLevel` |

Servers MUST validate tool inputs, enforce access controls, rate-limit
invocations and sanitize outputs.

---

Sources: https://modelcontextprotocol.io/specification/2026-07-28/server/tools,
https://modelcontextprotocol.io/specification/2026-07-28/server/utilities/caching,
https://modelcontextprotocol.io/specification/2026-07-28/server/utilities/pagination,
https://modelcontextprotocol.io/specification/2026-07-28/server/utilities/completion,
https://modelcontextprotocol.io/specification/2026-07-28/basic/patterns/progress,
https://modelcontextprotocol.io/specification/2026-07-28/basic/patterns/cancellation,
and the State Handle Hijacking section of
https://modelcontextprotocol.io/docs/2026-07-28/tutorials/security/security_best_practices
(page sources read from the specification repository on 2026-12-01).
