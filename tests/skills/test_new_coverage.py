"""0.3.0 coverage: header mirroring, structured output, MRTR state, tasks, negotiation, pages, Server Cards."""

from __future__ import annotations

import json

from mcp_server_skills import SERVER_CARD_SCHEMA, toolschema
from mcp_server_skills.report import EXIT_FINDINGS, EXIT_OK

LINT = "skills/mcp-review/scripts/lint_server.py"
PROBE = "skills/mcp-verify/scripts/probe.py"
NEW_STATIC = {"MCP022", "MCP023", "MCP033", "MCP072", "MCP073", "MCP092"}
NEW_PROBE = {"PRB014", "PRB035", "PRB053", "PRB054", "PRB060", "PRB061", "PRB062", "PRB070", "PRB071"}


def probe(run_script, url, *args):
    return run_script(PROBE, url, "--json", "--n", "1", "--timeout", "5", *args)


def tool(name="lookup", **schema):
    return {"name": name, "description": "Use this to look something up.", "inputSchema": {"type": "object", **schema}}


# -- static review -----------------------------------------------------------


def test_the_gap_fixture_trips_each_new_rule_once_it_is_modern(run_script, project):
    data = run_script(LINT, project("ts_v2_gaps"), "--json").json()
    found = {f["id"] for f in data["findings"]}
    assert NEW_STATIC <= found, NEW_STATIC - found
    by_id = {f["id"]: f for f in data["findings"]}
    assert "days" in by_id["MCP022"]["message"] and "number" in by_id["MCP022"]["message"]
    assert "apiKey" in by_id["MCP023"]["message"]
    assert "quote_late_fee" in by_id["MCP033"]["message"]
    assert "password" in by_id["MCP073"]["message"]
    assert all(f["severity"] == "warn" for f in data["findings"] if f["id"] in NEW_STATIC)
    legacy = run_script(LINT, project("ts_v2_gaps"), "--target", "2025-11-25", "--json").ids()
    assert not (NEW_STATIC & legacy), "these rules describe 2026-07-28 only"


def test_the_clean_v2_fixtures_stay_clean(run_script, project):
    for name in ("ts_v2", "py_v2", "vault_alexa"):
        found = run_script(LINT, project(name), "--json").ids()
        assert not (NEW_STATIC & found), (name, NEW_STATIC & found)


def _server(tmp_path, body: str):
    (tmp_path / "package.json").write_text('{"name": "n", "dependencies": {"@modelcontextprotocol/server": "^2.4.0"}}')
    (tmp_path / "index.ts").write_text(
        "import { createMcpHandler, inputRequired, McpServer } from '@modelcontextprotocol/server';\n"
        "const server = new McpServer({ name: 'n', version: '1' });\n"
        + body
        + "export default createMcpHandler(() => server);\n"
    )
    return tmp_path


def test_negative_controls_for_the_static_rules(run_script, tmp_path):
    root = _server(
        tmp_path,
        """
import { createRequestStateCodec } from '@modelcontextprotocol/server';
const codec = createRequestStateCodec({ secret: process.env.STATE_KEY });
server.registerTool('find', {
  description: 'Use this to find a book.',
  inputSchema: { type: 'object', properties: {
    region: { type: 'string', 'x-mcp-header': 'Region' },
    page_token: { type: 'string', 'x-mcp-header': 'Page-Token' },
    limit: { type: 'integer', 'x-mcp-header': 'Limit' } } },
  outputSchema: { type: 'object', properties: { n: { type: 'integer' } } },
}, async () => ({ content: [{ type: 'text', text: '{"n":1}' }], structuredContent: { n: 1 } }));
server.registerTool('delegated', {
  description: 'Use this to count.', inputSchema: { type: 'object', properties: {} },
  outputSchema: { type: 'object' },
}, countHandler);
server.registerTool('pay', { description: 'Use this to pay a fee.', inputSchema: { type: 'object', properties: {} } },
  async () => inputRequired({
    inputRequests: { card: { method: 'elicitation/create', params: {
      mode: 'url', message: 'Pay at the desk.', url: 'https://pay.example/x',
      requestedSchema: { type: 'object', properties: { password: { type: 'string' } } } } },
      name: { method: 'elicitation/create', params: { message: 'Your name?',
        requestedSchema: { type: 'object', properties: { fullName: { type: 'string' } } } } } },
    requestState: codec.encode({ step: 1 }) }));
const caps = meta['io.modelcontextprotocol/clientCapabilities'];
const result = caps.extensions?.['io.modelcontextprotocol/tasks'] ? { resultType: 'task' } : run();
""",
    )
    found = run_script(LINT, root, "--json").ids()
    assert not (NEW_STATIC & found), NEW_STATIC & found
    assert "MCP021" in found, "a valid annotation is still reported as a note"


def test_unsigned_state_is_only_flagged_without_any_integrity_primitive(run_script, tmp_path):
    body = (
        "const r = () => inputRequired({ inputRequests: {}, requestState: "
        "Buffer.from(JSON.stringify(s)).toString('base64') });\n"
    )
    assert "MCP072" in run_script(LINT, _server(tmp_path, body), "--json").ids()
    signed = body + "import { createHmac } from 'node:crypto';\nconst mac = createHmac('sha256', key);\n"
    (tmp_path / "index.ts").write_text((tmp_path / "index.ts").read_text().replace(body, signed))
    assert "MCP072" not in run_script(LINT, tmp_path, "--json").ids()


def test_the_extension_task_result_is_not_mistaken_for_2025_tasks(run_script, tmp_path):
    root = _server(
        tmp_path,
        "const ext = 'io.modelcontextprotocol/tasks';\n"
        "function start(): CreateTaskResult { return { resultType: 'task' } as CreateTaskResult; }\n",
    )
    found = run_script(LINT, root, "--json").ids()
    assert "MCP090" not in found and "MCP092" not in found


# -- the schema validator ----------------------------------------------------


def test_header_issues_cover_every_constraint():
    schema = {
        "type": "object",
        "properties": {
            "region": {"type": "string", "x-mcp-header": "Region"},
            "REGION2": {"type": "string", "x-mcp-header": "region"},
            "ratio": {"type": "number", "x-mcp-header": "Ratio"},
            "bad": {"type": "string", "x-mcp-header": "Not A Token"},
            "empty": {"type": "boolean", "x-mcp-header": ""},
            "nested": {"type": "object", "properties": {"zone": {"type": "integer", "x-mcp-header": "Zone"}}},
            "tags": {"type": "array", "items": {"type": "string", "x-mcp-header": "Tag"}},
            "either": {"oneOf": [{"type": "object", "properties": {"k": {"type": "string", "x-mcp-header": "K"}}}]},
            "api_key": {"type": "string", "x-mcp-header": "Key"},
        },
    }
    kinds = {(i.path, i.kind) for i in toolschema.header_issues(schema)}
    assert ("REGION2", "duplicate") in kinds and ("ratio", "type") in kinds
    assert ("bad", "name") in kinds and ("empty", "name") in kinds
    assert ("tags.<items>", "unreachable") in kinds
    assert any(kind == "unreachable" and path.startswith("either") for path, kind in kinds)
    assert ("api_key", "sensitive") in kinds
    assert not any(path in ("region", "nested.zone") for path, _ in kinds), "valid annotations, one of them nested"
    assert toolschema.header_issues({"type": "object", "properties": {"q": {"type": "string"}}}) == []
    assert toolschema.header_issues(None) == []
    assert not toolschema.looks_secret("page_token") and toolschema.looks_secret("accessToken")


# -- live probe --------------------------------------------------------------


def test_a_conforming_server_passes_the_new_checks_and_counts_its_requests(run_script, fake_server):
    data = probe(run_script, fake_server("dual"), "--legacy", "--server-card").json()
    assert data["findings"] == []
    checks = {c["check"]: c["ok"] for c in data["discovered"]["checks"]}
    assert checks["unsupported protocol version"] and checks["unknown method"] and checks["server card"]
    assert data["discovered"]["server_card"]["served"] is False, "no card is not a finding"
    # discover, 2 lists, 2 header cases, 2 negotiation, initialize + initialized + list, 1 latency round (3), GET, card
    assert data["discovered"]["requests_sent"] == 15


def test_an_unsupported_version_that_is_served_and_a_wrong_unknown_method_status(run_script, fake_server):
    found = probe(run_script, fake_server("dual", any_version=True, unknown_status=400))
    assert {"PRB014", "PRB053"} <= found.ids()
    assert found.returncode == EXIT_OK, "both are warnings"
    assert "PRB014" in probe(run_script, fake_server("lax")).ids()


def test_pages_are_followed_and_must_share_a_cache_scope(run_script, fake_server):
    tools = [tool(f"t{i}") for i in range(5)]
    same = probe(run_script, fake_server("dual", tools=tools, page_size=2)).json()
    assert same["findings"] == [] and same["discovered"]["tools"] == 5 and same["discovered"]["pages"] == 3
    assert same["discovered"]["tool_names"] == [f"t{i}" for i in range(5)]
    mixed = probe(run_script, fake_server("dual", tools=tools, page_size=2, page_scopes=["private", "public"]))
    assert mixed.ids() == {"PRB035"}
    long = probe(run_script, fake_server("dual", tools=[tool(f"t{i}") for i in range(12)], page_size=1)).json()
    assert long["discovered"]["pages"] == 5 and long["discovered"]["pages_truncated"] is True


def test_listed_tool_schemas(run_script, fake_server):
    tools = [
        tool("ok", properties={"region": {"type": "string", "x-mcp-header": "Region"}}),
        tool("bad_type", properties={"ratio": {"type": "number", "x-mcp-header": "Ratio"}}),
        tool("leaky", properties={"password": {"type": "string", "x-mcp-header": "Pass"}}),
        dict(tool("no_output"), outputSchema=None),
    ]
    result = probe(run_script, fake_server("dual", tools=tools))
    assert result.ids() == {"PRB060", "PRB061", "PRB062"}
    assert result.returncode == EXIT_FINDINGS, "an invalid annotation hides the tool from clients: an error"
    by_id = {f["id"]: f for f in result.json()["findings"]}
    assert "bad_type" in by_id["PRB060"]["message"] and "leaky" in by_id["PRB061"]["message"]


def test_sse_without_the_buffering_header_is_a_note(run_script, fake_server):
    assert "PRB054" in probe(run_script, fake_server("dual", sse=True, accel=False)).ids()
    assert "PRB054" not in probe(run_script, fake_server("dual", sse=True)).ids()


def _card(url: str, **over) -> dict:
    card = {
        "$schema": SERVER_CARD_SCHEMA,
        "name": "example-org/fake",
        "version": "1",
        "description": "A fake.",
        "remotes": [{"type": "streamable-http", "url": url, "supportedProtocolVersions": ["2026-07-28", "2025-11-25"]}],
    }
    card.update(over)
    return card


def test_a_server_card_is_compared_with_the_live_server(run_script, fake_server):
    import fake_mcp

    def run(make_card):
        server, url = fake_mcp.serve("dual")
        server.RequestHandlerClass = fake_mcp.make_handler("dual", None, True, 0.0, card=make_card(url))
        try:
            return probe(run_script, url, "--server-card")
        finally:
            server.shutdown()
            server.server_close()

    good = run(_card)
    assert good.json()["findings"] == [] and good.json()["discovered"]["server_card"]["served"] is True
    stale = run(
        lambda url: _card(
            url,
            version="9",
            remotes=[{"type": "streamable-http", "url": url, "supportedProtocolVersions": ["2024-11-05"]}],
        )
    )
    message = stale.json()["findings"][0]["message"]
    assert stale.ids() == {"PRB070"} and "version '9'" in message and "2024-11-05" in message
    leaky = run(
        lambda url: _card(
            url,
            remotes=[
                {
                    "type": "streamable-http",
                    "url": url,
                    "headers": [
                        {"name": "Authorization", "isSecret": True, "value": "Bearer abcdefghijklmnopqrstuvwxyz"}
                    ],
                }
            ],
        )
    )
    assert leaky.ids() == {"PRB071"} and leaky.returncode == EXIT_FINDINGS
    templated = run(
        lambda url: _card(
            url,
            remotes=[
                {
                    "type": "streamable-http",
                    "url": url,
                    "headers": [{"name": "Authorization", "isSecret": True, "value": "Bearer {token}"}],
                }
            ],
        )
    )
    assert templated.json()["findings"] == []
    other = run(lambda url: {"hello": "world"})
    assert other.json()["findings"] == [] and other.json()["discovered"]["server_card"]["served"] is False


def test_the_card_is_only_fetched_when_asked(run_script, fake_server):
    data = probe(run_script, fake_server("dual")).json()
    assert "server_card" not in data["discovered"]


def test_every_new_id_is_catalogued_with_its_severity():
    from mcp_server_skills.catalog import CATALOG

    for fid in NEW_STATIC | NEW_PROBE:
        assert fid in CATALOG
    assert CATALOG["PRB060"].severity == CATALOG["PRB071"].severity == "error"
    assert json.dumps(sorted(NEW_PROBE))
