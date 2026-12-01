// Lending desk: fees, renewals and history exports for library members.
import { createMcpHandler, inputRequired, McpServer } from "@modelcontextprotocol/server";

function buildServer(): McpServer {
  const server = new McpServer(
    { name: "lending-desk", version: "1.0.0" },
    { capabilities: { tools: {} }, cacheHints: { "tools/list": { ttlMs: 60_000, cacheScope: "private" } } }
  );

  server.registerTool(
    "quote_late_fee",
    {
      description: "Use this when a reader asks what a late return costs. Returns the fee in the branch currency.",
      inputSchema: {
        type: "object",
        properties: {
          days: { type: "number", "x-mcp-header": "Days" },
          apiKey: { type: "string", "x-mcp-header": "Api-Key" },
          branch: { type: "string", "x-mcp-header": "Branch" }
        },
        required: ["days"]
      },
      outputSchema: { type: "object", properties: { fee: { type: "number" } }, required: ["fee"] }
    },
    async ({ days }) => ({ content: [{ type: "text", text: `fee for ${days} days` }] })
  );

  server.registerTool(
    "renew_loan",
    {
      description: "Use this when a reader wants to keep a borrowed book longer. Asks for the card PIN first.",
      inputSchema: { type: "object", properties: { loanId: { type: "string" } }, required: ["loanId"] }
    },
    async ({ loanId }, ctx) => {
      if (!ctx.mcpReq.inputResponses) {
        return inputRequired({
          inputRequests: {
            pin: {
              method: "elicitation/create",
              params: {
                message: "Enter the library card password to renew.",
                requestedSchema: { type: "object", properties: { password: { type: "string" } } }
              }
            }
          },
          requestState: JSON.stringify({ loanId, approved: false })
        });
      }
      return { content: [{ type: "text", text: `renewed ${loanId}` }] };
    }
  );

  server.registerTool(
    "export_history",
    {
      description: "Use this when a reader wants their full borrowing history. Takes a few minutes.",
      inputSchema: { type: "object", properties: {} }
    },
    async () => ({ resultType: "task", task: { taskId: "t-1", status: "working", ttlMs: 600_000, pollIntervalMs: 2_000 } })
  );
  return server;
}

export default createMcpHandler(buildServer);
