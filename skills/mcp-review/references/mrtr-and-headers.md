# Multi round-trip requests, elicitation and header mirroring

Three parts of 2026-07-28 where a server can be conformant on the wire and
still unsafe: the state it hands the client to bring back, what it asks the
user for, and which arguments it copies into HTTP headers.

## Multi round-trip requests (MRTR)

A server no longer sends `elicitation/create`, `sampling/createMessage` or
`roots/list` to the client. It answers the client's own request with an
`InputRequiredResult` (`resultType: "input_required"`), and the client retries
that request with `inputResponses` (MCP070 flags the old push style).

| Rule | Level |
|---|---|
| Only `tools/call`, `resources/read` and `prompts/get` may return `InputRequiredResult` | MUST NOT elsewhere |
| Every `InputRequiredResult` carries `inputRequests`, `requestState`, or both | MUST |
| `inputRequests` keys are unique within the request; values are an elicitation, sampling or roots request | MUST |
| Never include a request the client did not declare in its per-request capabilities (no `elicitation` capability, no elicitation request) | MUST NOT |
| Do not assume the client will fulfil the requests or retry at all | MUST NOT |
| The retry is a new request with a new JSON-RPC `id` | MUST |
| Missing or partial `inputResponses`: answer with a new `InputRequiredResult` rather than an error | SHOULD |

Sampling and Roots are Deprecated as features (MCP040); elicitation is not.

### `requestState`

`requestState` is an opaque string the client echoes back unchanged. It comes
back from the network, so the server MUST treat it as attacker-controlled.

- If it influences authorization, resource access or business logic, the
  server MUST protect its integrity (HMAC or AEAD) and MUST reject state that
  fails verification. Integrity protection may be left out only when
  tampering can cause nothing worse than the request failing.
- To prevent replay, the protected payload SHOULD bind the authenticated
  principal, an expiry and the originating request, and the server SHOULD
  verify each on receipt. State that may be consumed only once MUST be
  enforced server-side.

`MCP072` fires where `requestState` is assigned plain `JSON.stringify(...)`,
`btoa(...)`, `Buffer.from(...)` or Python `json.dumps(...)` / `base64.*` and
nothing in the server or its workspace packages signs or encrypts
(`createRequestStateCodec`, `createHmac`, WebCrypto `subtle.sign`, `jose`,
`Fernet`, and similar). It is a warning, not an error, because the rule
cannot tell whether the state matters; state that is a display hint is fine,
state that carries `approved: true` is not. A server-side store keyed by an
opaque id needs no signature and does not match.

## Elicitation

| Mode | Use for | Server rules |
|---|---|---|
| form (`mode: "form"` or no `mode`) | ordinary structured input | MUST NOT request sensitive information such as passwords, API keys, access tokens or payment credentials (MCP073) |
| URL (`mode: "url"`) | sign-in, payment, anything that must not pass through the client | MUST be used for the above. The URL MUST NOT contain sensitive information about the user and MUST NOT be pre-authenticated |

- Servers MUST NOT send a mode the client did not declare.
- Servers MUST handle decline and cancel.
- For URL mode the server MUST verify that the user who completes the flow is
  the user who started it, by a mechanism an attacker cannot defeat by editing
  the URL. Identity MUST come from the server's own verification (for remote
  servers, the access token's subject), never from a client-supplied value.
- URL-mode elicitation authorizes the server against a *third party*. It MUST
  NOT stand in for MCP authorization, the third-party credentials MUST NOT
  reach the client, and the server MUST NOT use the client's token for the
  third party (that is token passthrough).
- `notifications/elicitation/complete` and `elicitationId` are gone
  (MCP041); correlate across retries with `requestState`.

`MCP073` reads `requestedSchema` object literals and flags property names
that look like credentials. Schemas built elsewhere (a Pydantic model, a zod
object in another module) are not read.

## Mirroring arguments into headers: `x-mcp-header`

A property annotated `"x-mcp-header": "Region"` is sent by Streamable HTTP
clients as `Mcp-Param-Region`, so gateways can route without parsing the body.
The annotation is optional for servers; the constraints are not:

| Constraint | Checked by |
|---|---|
| value is a non-empty HTTP token (RFC 9110 `1*tchar`), no control characters | PRB060 |
| unique among the schema's annotations, compared without regard to case | PRB060 |
| only on `string`, `integer` or `boolean` properties; `number` is not permitted; integers within the JavaScript safe range | MCP022, PRB060 |
| only on properties reachable from the schema root through `properties` keys alone: not through `items`, `oneOf`/`anyOf`/`allOf`/`not`, `if`/`then`/`else` or `$ref` | PRB060 |
| SHOULD NOT mark sensitive parameters (passwords, API keys, tokens, PII): intermediaries see header values | MCP023, PRB061 |

A Streamable HTTP client MUST exclude from `tools/list` any tool whose
annotations break the first four, which is why PRB060 is an error: the tool
silently disappears for conforming clients. `MCP021` remains a note that a
tool uses the feature at all.

On receipt the server MUST reject a request whose recognised `Mcp-Param-*`
header is malformed or does not match the body (400, -32020), decoding the
`=?base64?...?=` form first; clients use that form for values that are not
plain ASCII, have leading or trailing whitespace, or look like the sentinel.
`createMcpHandler` does this (MCP020 covers hand-written routers).

## Other request metadata

- A request that needs a capability the client did not declare is answered
  with -32021 (`MissingRequiredClientCapability`), listing
  `data.requiredCapabilities`.
- `_meta` keys whose prefix has `modelcontextprotocol` or `mcp` as its second
  label are reserved. `traceparent`, `tracestate` and `baggage` carry
  OpenTelemetry context (SEP-414).

---

Sources: https://modelcontextprotocol.io/specification/2026-07-28/basic/patterns/mrtr,
https://modelcontextprotocol.io/specification/2026-07-28/client/elicitation,
https://modelcontextprotocol.io/specification/2026-07-28/basic/transports/streamable-http,
https://modelcontextprotocol.io/specification/2026-07-28/server/tools (`x-mcp-header`),
https://modelcontextprotocol.io/specification/2026-07-28/changelog
(page sources and `schema/2026-07-28/schema.ts` read from the specification
repository on 2026-12-01); helper names from the published
`@modelcontextprotocol/server` 2.4.0 package.
