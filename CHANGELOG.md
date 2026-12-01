# Changelog

## 0.3.0 — 2026-12-01

MCP 2026-07-28 is still the current revision (the next is targeted for
2027-03-30), so this release fills in the parts of it the plugin did not read
and re-pins what moved. Facts were read from the specification repository's
page sources and `schema/2026-07-28/schema.ts`, the published
`@modelcontextprotocol/server` 2.4.0 package and the ext-server-card
repository, rather than from summarised pages.

**May change a CI result.** The static ids below are warnings a review that
was clean under 0.2.0 can now raise; under `--strict` that fails the gate.
`PRB060` and `PRB071` are errors.

Added findings:

| Id | Severity | What it catches |
|---|---|---|
| `MCP022` | warn | `x-mcp-header` on a `number`, object or array property |
| `MCP023` | warn | `x-mcp-header` on a credential-looking parameter |
| `MCP033` | warn | `outputSchema` declared, inline handler returns `content` only |
| `MCP072` | warn | `requestState` serialized with no signing or encryption anywhere in the server |
| `MCP073` | warn | a form-mode `requestedSchema` asks for a password, key or token |
| `MCP092` | warn | `resultType: "task"` where the tasks extension id is never read |
| `PRB014` | warn | an unsupported protocol version not refused with 400 / -32022 and `data.supported` |
| `PRB035` | warn | pages of `tools/list` with different `cacheScope` |
| `PRB053` | warn | an unknown method not answered with 404 / -32601 |
| `PRB054` | info | an SSE response without `X-Accel-Buffering: no` |
| `PRB060` | error | a listed tool with an invalid `x-mcp-header` annotation (clients must drop it) |
| `PRB061` | info | a listed tool mirroring a credential-looking parameter |
| `PRB062` | warn | a listed `outputSchema` that is not an object |
| `PRB070` | warn | a Server Card that contradicts `server/discover` (`--server-card`) |
| `PRB071` | error | a credential in a Server Card (`--server-card`) |

Changed:

- `probe.py` follows `nextCursor` (at most five pages), so `discovered.tools`
  and `tool_names` now cover the whole list, not the first page; this is what
  `tools_lock.py --tools-from` and `lint_alexa.py --tools-from` read.
- `probe.py` no longer accepts `resultType: "task"` on discover and list
  results: it declares no extension, so a task there is wrong (`PRB030`).
- `probe.py` sends two more requests (negotiation) per run and reports
  `discovered.requests_sent`. `--n 20 --legacy` is 71 requests; the README
  said "about 65" and one reference "about 80".
- `MCP090` is no longer raised for `CreateTaskResult` when the tasks extension
  id is present: that is the extension's own result type.
- `MCP070` recognises Python `Resolve(...)` parameters as MRTR.
- `MCP040`, `MCP082` and the 2026-07-28 reference state the HTTP+SSE removal
  schedule correctly (three months after SEP-2596 reaches Final, not the
  2027-07-28 rule the other deprecated features follow).
- `MCP063` wording: the list must not vary per connection and may vary by
  authorization.
- Pins: `@modelcontextprotocol/server`, `/client`, `/core` 2.4.0; `/sdk`
  1.32.2; `/node` 2.1.2 (peer `@modelcontextprotocol/server` ^2.4.0);
  ext-apps 2.0.4. A project on 2.3.1 now gets `MCP002` (info).
- `discover.py` reports MCP Registry `server.json` files under
  `discovered.registry`.

Documentation: six new references (`mcp-review`: `tools-and-results.md`,
`mrtr-and-headers.md`, `extensions.md`, `publishing.md`; `mcp-auth`:
`auth-extensions.md`, `security.md`); the upgrade playbook covers the
six-month release cycle and the draft's two changes; `probe-checks.md` showed
client version 0.1.0.

Not added, on purpose: findings for the authorization extensions and for
`server.json` (neither can be read reliably from server code, and the
Registry is in preview); anything derived from the draft revision.

Tests: 462 → 502; a new fixture `tests/fixtures/projects/ts_v2_gaps`.

Repository: CI now comes from the reusable workflows in
[alexaiarchitect/plugin-ci](https://github.com/alexaiarchitect/plugin-ci)
v0.1.0, pinned by commit (`.github/workflows/ci.yml`: pytest on Python 3.10
and 3.13 plus `claude plugin validate --strict`, lint, skill scan, secret
scan; `scorecard.yml`; Dependabot; `.pre-commit-config.yaml`). To pass its
lint job the Python sources were formatted with ruff (line length 120, safe
fixes; no behaviour change) and the eval scaffolding with shfmt, and the
scripts under `skills/*/scripts/` are now executable.

## 0.2.0 — 2026-10-05

Every friction logged during the plugin's first real-world use on an Alexa+
MCP server (friction log rows F01–F22; the rows that belonged to other plugins
are not listed here) is resolved below. Each fix has a regression test in
`tests/skills/test_friction_regressions.py` (named `test_fNN_*`), replayed on
`tests/fixtures/projects/vault_alexa`, an anonymized copy of that server.

| # | Friction | Resolution |
|---|---|---|
| F01 | `route.py` printed the band table and then `0 error(s), 0 warning(s)` | **Fixed.** `GapReport.rollup` carries counts a report summarises but does not list; the router fills it from `findings_by_band`, so the JSON `summary` and the closing line add up the table ("… across the review bands above"). Gaps are counted too (`summary.gaps`, "N gap(s)"). |
| F02 | `file` / `line` were null for every finding | **Fixed.** Every finding's JSON carries `file` (= `path`) and an integer `line`: parsed from a `line N` locator, or looked up in the file for a named locator (MCP001/002/004/005 now point at the dependency's line in `package.json`). Findings about something *absent* (MCP012 "nothing answers `server/discover`") still have no line, by nature. |
| F03 | scripts left `__pycache__` in the plugin | **Fixed.** Every script sets `sys.dont_write_bytecode = True` before importing the library; the test conftest does the same and pytest runs with `-p no:cacheprovider`. A hygiene test enforces the line in every script; a regression test runs scripts from a copy of the plugin and finds no `__pycache__`. |
| F04 | TS01 bumped ext-apps to 2.x without its required peers; `strict-peer-dependencies` unseen | **Fixed.** TS01 reads the target release's `peerDependencies` / `peerDependenciesMeta` (an installed 2.x copy first, else the pinned table: ext-apps 2.0.3 requires `@modelcontextprotocol/client` and `/core` ^2.0.0) and adds the missing ones where the dependency lives — catalog entry + `"catalog:"`, or a range in `package.json`. `.npmrc` / `pnpm-workspace.yaml` strict-peer settings are read; the plan carries step `notes` and `MIG004` (warn when strict and peers were missing). |
| F05 | cache-hint option shape marked **U** | **Fixed.** Promoted to **V (source)** from the SDK 2.3.1 source (`server.ts` `ServerOptions.cacheHints`, `resultCacheHints.ts` `CACHEABLE_RESULT_METHODS`); TS07's `after` is now the exact snippet and `ts-v1-to-v2.md` documents the type. |
| F06 | TS03 did not say the legacy leg answers SSE | **Fixed.** TS03's `why` states it, and its `after` shows the `isLegacyRequest` + `WebStandardStreamableHTTPServerTransport({ sessionIdGenerator: undefined, enableJsonResponse: true })` composition for buffered hosts; `ts-v1-to-v2.md` explains `responseMode` shapes modern exchanges only (verified in `createMcpHandler.ts`). |
| F07 | `--profile alexa` reported the Alexa-correct bare 401 as warning PRB041 | **Fixed.** Under `--profile alexa` a 401 without `WWW-Authenticate` is PRB041 at **info**, citing the ALX050 conflict; the generic profile is unchanged. |
| F08 | the GET check was sent without the token | **Fixed.** The GET carries the token when one was given; an anonymous GET answered 401 is recorded as "401 (auth before method)", not PRB051. The fake server gained an `auth_get` shape to test both. |
| F09 | `lint_alexa.py` reviewed every `registerTool`, both profiles | **Fixed.** `--profile alexa` reads profile gating statically (enclosing `if (alexa)`, an earlier `if (alexa) { … return }`, `register*Alexa*` functions, `alexa/` paths); `--tools a,b` / `--tools-from probe.json` (probe `discovered.tool_names`, a `tools/list` result, or a list; gateway `target___` prefixes stripped) is exact and wins; `--exclude-tools`. `discovered.units[].scope` lists what was reviewed and why the rest was left out. A `WWW-Authenticate` sent only on a guarded branch is ALX050 at info under the profile, or when the probe report shows the endpoint answered a bare 401. |
| F10 | ALX041 flagged the voice-correct fixed page of five | **Fixed.** A list tool passes with a `limit` bounded at 5, a server-side page size ≤ 5 in the handler (`limit: 5`, `limit: MAX_VOICE_OPTIONS` resolved through `const X = N` anywhere in the unit), or a `page_token`/`cursor` input and no `limit` input. The message says how it judged ("server-side page size PAGE = 10"). |
| F11 | AUT021 was an error on a token-endpoint façade relaying HTTP Basic | **Fixed.** AUT021 now classifies the relay: a fetch to a token endpoint behind a `^Basic ` check is **info** (client authentication per RFC 6749 §2.3.1, allowed); a relay to a token endpoint with no scheme check is a qualified **warn** saying which header class to forward; any other forwarded `Authorization` stays an **error** ("a bearer access token"). |
| F12 | MCP032 flagged `cacheScope: 'public'` on `server/discover` | **Fixed.** A public hint whose key is `server/discover` (static server info) is not raised; other public hints on an authenticating server still are, with their line. |
| F21 | `alexa-ai-cli.md` lacked account linking and PRM-driven scopes | **Fixed.** The reference has `alexa-ai configure-account-linking --addon-id … --stage development --client-id …` (secret via masked prompt / `ALEXA_CLIENT_SECRET`), the PRM `scopes_supported` discovery, and records that no page names the npm package (**U**). The conflict with the authentication page's fixed `mcp:*` scopes is a new finding, `ALX054` (`check_prm.py --alexa`; warn when PRM lists no scopes). |
| F22 | `tools_lock.py` locked both profiles; `check_prm.py --alexa` recommended CIMD and missed the issuer façade | **Fixed.** `tools_lock.py` takes the same scope flags as `lint_alexa.py` and records the scope in the lock. Under `--alexa`, AUT031 (CIMD) is not raised, and `ALX055` reports an AS metadata `issuer` that is not the tokens' `iss` (warn with `--token-iss`; info when inferred from a `jwks_uri` on another origin). |

Also, from the independent review:

- `spec-2026-07-28.md`: rows 6 and 8 now agree with the changelog
  (re-read 2026-10-05): major 8 defines only `complete` and `input_required`;
  `"task"` is the tasks extension's own value, returned only to clients that
  declared the extension. `probe.py` accepts extension result types.
- The verified-facts ledger (maintainer working notes, not shipped): every
  **V** row names its source as a full URL (no more "same", "changelog major
  3", "quickstart"); new rows for the account-linking page, the ext-apps peers
  and the legacy-leg transport. A test checks the URL rule when the ledger is
  present.

New finding ids: `MIG004`, `ALX054`, `ALX055` (catalogued in
`skills/mcp-server/references/findings.md`). Tests: 415 → 462.

## 0.1.0 — 2026-10-05

First release.
