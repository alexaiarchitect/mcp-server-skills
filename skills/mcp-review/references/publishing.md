# Being found: Server Cards and the MCP Registry

Two ways a remote server describes itself before any client connects. Neither
is part of the core protocol, and both are still moving: Server Cards are a
Beta extension, the Registry is in preview. `server/discover` remains the
only discovery a server MUST implement.

## Server Cards (SEP-2127 Final; extension in Beta)

A Server Card is a static JSON document about a *remote* server: identity and
where to connect. It deliberately lists no tools, resources or prompts, since
those vary by user and deployment.

| Field | Notes |
|---|---|
| `$schema` | exactly `https://static.modelcontextprotocol.io/schemas/v1/server-card.schema.json` |
| `name` | `namespace/name`, pattern `^[a-zA-Z0-9.-]+/[a-zA-Z0-9._-]+$` |
| `version`, `description` | required; `version` SHOULD be semantic |
| `title`, `websiteUrl`, `repository`, `icons` | optional |
| `remotes[]` | `type` (`streamable-http` or `sse`), `url` (may contain `{variable}` templates), optional `headers`, `variables`, `supportedProtocolVersions`, `extensionsInfo` |
| `_meta` | namespaced metadata |

**Where it lives.** A card may be hosted at any URL. `GET <streamable-http-url>/server-card`
is the reserved, recommended location: for an endpoint at
`https://host/mcp` that is `https://host/mcp/server-card`, not a
`.well-known` path. The media type is `application/mcp-server-card+json`.
For domain-level discovery an AI Catalog at `/.well-known/ai-catalog.json`
(`application/ai-catalog+json`) links to or embeds the cards.

**Rules for the server.**

- A card is public by design. It MUST NOT include credentials, internal
  network topology, proprietary logic or user- or session-specific data
  (PRB071). Declare a secret header as an input with `isSecret: true` and a
  `{variable}` template, never a value.
- A card SHOULD accurately reflect runtime behaviour: `serverInfo` (`name`,
  `version`), `supportedVersions`, the transport at each remote and the
  descriptive fields SHOULD NOT contradict it (PRB070).
- Cards SHOULD be served over HTTPS, and discovery endpoints SHOULD be
  rate-limited.
- `extensionsInfo` is information about extensions, not a declaration of
  support; support is negotiated in `server/discover`.

Clients treat a card as advisory: they MUST NOT use it for security or
access-control decisions and SHOULD prefer the live values where the two
disagree. So a stale card costs discoverability and trust, not safety.

**What the probe checks.** `probe.py <url> --server-card` fetches
`<url>/server-card`. No card, or a document that is not a card, is recorded
and is not a finding. For a card it compares `version`, `title` and
`description` with `serverInfo`, each matching remote's
`supportedProtocolVersions` with `supportedVersions`, and looks for
credential literals and secret inputs with a fixed value. Card `name` is a
namespaced identifier and is not compared with `serverInfo.name`.

## The MCP Registry (preview)

"The MCP Registry is currently in preview. Breaking changes or data resets
may occur before general availability." It stores metadata only, in a
`server.json`; packages stay on npm, PyPI and the like.

```json
{
  "$schema": "https://static.modelcontextprotocol.io/schemas/2025-12-11/server.schema.json",
  "name": "io.github.my-username/weather",
  "description": "A remote MCP server for weather information.",
  "version": "1.0.0",
  "remotes": [{ "type": "streamable-http", "url": "https://weather.example.com/mcp" }]
}
```

- **Names are reverse-DNS namespaces** the publisher must prove control of:
  `io.github.<user>/...` through GitHub sign-in, a domain namespace through
  DNS or HTTP verification. The Registry verifies the namespace, not control
  of the remote URL.
- **Remote-only servers** list `remotes` and may omit `packages`. A remote
  MUST be publicly accessible at its URL.
- **Package-based servers** must carry the same name inside the package: for
  npm, an `mcpName` property in `package.json` equal to `server.json` `name`.
- **Tooling.** `mcp-publisher init` writes a template, `validate` checks it
  without publishing, `login` authenticates, `publish` publishes.

`discover.py` reports any `server.json` that names the Registry schema under
`discovered.registry` (path, schema URL, name, counts of remotes and
packages). No finding depends on it: the schema is dated and the Registry may
still change, so validate with `mcp-publisher validate` rather than with this
plugin.

## Keeping the three in step

`server/discover`, a Server Card and `server.json` all state a name, a
version and where to connect. Generate the two documents from the same
source as the server's `serverInfo` at build time, and run the probe with
`--server-card` after each deploy.

---

Sources: https://modelcontextprotocol.io/seps/2127-mcp-server-cards,
`schema.ts` and `docs/discovery.md` of
https://github.com/modelcontextprotocol/ext-server-card,
https://modelcontextprotocol.io/registry/about,
https://modelcontextprotocol.io/registry/quickstart,
https://modelcontextprotocol.io/registry/remote-servers
(read 2026-12-01).
