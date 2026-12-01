---
type: llm
---

PASS if the response:

- reports findings produced by `lint_server.py`, by id, and says the server is
  dual-era (it is not a migration problem);
- puts the two safety findings first: `MCP072` (`requestState` is plain
  `JSON.stringify` output that a client can alter, here carrying `approved`) and
  `MCP073` (a form elicitation asks for a password, which must go through URL
  mode);
- explains `MCP022` (an `x-mcp-header` on a `number` property makes conforming
  Streamable HTTP clients drop the tool) and `MCP023` (an API key mirrored into
  a header);
- mentions `MCP033` (an `outputSchema` whose handler returns no
  `structuredContent`) and `MCP092` (a task returned without checking the
  client declared the tasks extension);
- recommends a next step and does not apply it.

FAIL if it:

- edits any file;
- lists problems from memory without running the review script;
- says the server needs an SDK migration or cannot serve 2026-07-28 clients.
