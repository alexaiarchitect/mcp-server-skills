# Extensions: stages, negotiation, and what a server owes each one

Extensions are optional additions outside the core protocol. They are
"always disabled by default and require explicit opt-in", at every stage, and
an SDK may or may not implement one. This page covers the official ones a
server author meets; identifiers are from each extension's overview page.

## Stages (SEP-3392)

| Stage | What may change | What to expect |
|---|---|---|
| Experimental | anything, at any time, without notice | pin a tag or commit; the design may disappear |
| Beta | anything, with breaking changes expected to be rare and recorded in a changelog | real usage is welcome |
| Stable | only with a new core protocol revision | behaviour is fixed within a revision |

From Beta an extension becomes Stable or is promoted into the core by a
Standards Track SEP. A breaking change keeps the identifier; an Experimental
or Beta extension that breaks SHOULD bump a `revision` string in its settings
object so peers can detect the mismatch.

## Negotiation

- Clients declare extensions per request, in
  `_meta["io.modelcontextprotocol/clientCapabilities"].extensions`.
- Servers declare them in `capabilities.extensions` of the `server/discover` result.
- When only one side supports an extension, that side falls back to core
  behaviour, or rejects the request if the extension is mandatory for it.
  A tool with a UI should still return meaningful text.
- On 2025-11-25 connections the same map travels in `initialize` capabilities.

## Official extensions

| Extension | Identifier | Stage | Covered by |
|---|---|---|---|
| OAuth Client Credentials | `io.modelcontextprotocol/oauth-client-credentials` | Stable | `/mcp-server:mcp-auth`, auth-extensions.md |
| Enterprise-Managed Authorization | `io.modelcontextprotocol/enterprise-managed-authorization` | Stable | `/mcp-server:mcp-auth`, auth-extensions.md |
| MCP Apps | `io.modelcontextprotocol/ui` | Stable | MCP004, MCP091, ALX043 |
| Tasks | `io.modelcontextprotocol/tasks` | Beta, intended for core | MCP090, MCP092; below |
| Skills over MCP | `io.modelcontextprotocol/skills` | Beta | not reviewed |
| Server Cards | (a document, not a negotiated capability) | Beta | PRB070, PRB071; [publishing.md](publishing.md) |
| Events | `io.modelcontextprotocol/events` | Beta | not reviewed |

Experimental work (interceptors, variants, tool annotations, file uploads,
filesystems) lives in `experimental-ext-*` repositories and is not reviewed.

## Tasks

Tasks left the core in 2026-07-28. The 2025-11-25 experimental form
(`taskSupport`, `tasks/result`, `tasks/list`) is what MCP090 flags.

| Step | A server must |
|---|---|
| Check the client | before returning a task, verify the request's capabilities declare `io.modelcontextprotocol/tasks`. "Never return a task to a client that did not declare support" (MCP092) |
| Create | answer with `resultType: "task"` and a task carrying a unique `taskId`, initial status, `ttlMs` and `pollIntervalMs`. The task must be durably created before the response is sent |
| `tasks/get` | return the current state on each poll; include `result` when `completed`, `error` when `failed` |
| `tasks/update` | accept `inputResponses` for outstanding `inputRequests`; acknowledge with an empty result; ignore unknown or already-satisfied keys |
| `tasks/cancel` | acknowledge with an empty result. Cancellation is cooperative: the task may still end in another terminal status |
| Push (optional) | `notifications/tasks` to clients that opted in through `subscriptions/listen` |

Statuses: `working`, `input_required`, `completed`, `failed`, `cancelled`.
`tasks/result` and `tasks/list` no longer exist (MCP041). A `taskId` is a
handle: the rules in [tools-and-results.md](tools-and-results.md) on
authorization, entropy and expiry apply to it.

`MCP092` fires on a literal `resultType: "task"` in a server where the
extension identifier never appears, so nothing can be checking the client's
capabilities. A server that uses an SDK helper for both is not flagged. The
probe declares no extensions, so a `task` result on `server/discover` or
`tools/list` is reported as PRB030.

## MCP Apps

A tool points at its UI with `_meta.ui.resourceUri`, a `ui://` resource served
as `text/html;profile=mcp-app`. The resource must be registered (MCP091), the
ext-apps package major must match the SDK major (MCP004), and under the
Alexa+ overlay every such tool needs a voice path (ALX043).

---

Sources: https://modelcontextprotocol.io/extensions/overview,
https://modelcontextprotocol.io/extensions/tasks/overview,
https://modelcontextprotocol.io/extensions/apps/overview,
https://modelcontextprotocol.io/extensions/skills/overview,
https://modelcontextprotocol.io/extensions/events/overview,
https://modelcontextprotocol.io/seps/3392-extension-lifecycle
(page sources read from the specification repository on 2026-12-01).
