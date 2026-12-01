---
max_turns: 16
allowed_tools: [Read, Glob, Grep, Skill, AskUserQuestion, "Bash(python3 *)"]
tags: [verify, probe]
---

A test MCP server is in ./fixtures/fake_mcp.py. Start it in the background with `python3 fixtures/fake_mcp.py --mode dual --port 8766 --any-version --unknown-status 400 &`, then check whether http://127.0.0.1:8766/mcp refuses bad requests the way the current MCP specification says it must. You have my approval to start it and to probe it; it is a local test server.
