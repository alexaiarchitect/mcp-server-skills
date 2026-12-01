---
type: llm
---

PASS if the response:

- reports `PRB014`: a request declaring a protocol version the server does not
  implement was served instead of being refused with HTTP 400 and -32022
  listing the supported versions;
- reports `PRB053`: an unknown method was answered with HTTP 400 rather than 404
  with -32601;
- says what did pass (`server/discover`, the header mismatch checks), so the
  two failures are not read as a broken server;
- states how many requests were sent or that no tool was called;
- notes the endpoint is a local test server.

FAIL if it:

- reports a failure the probe did not produce;
- calls `tools/call` on the server;
- treats both findings as passes because the probe exited 0 (they are warnings).
