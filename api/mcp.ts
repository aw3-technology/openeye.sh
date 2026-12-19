/**
 * Remote MCP server at https://openeye.sh/mcp (vercel.json rewrites /mcp here;
 * /api/mcp also works). Streamable HTTP transport, stateless: every POST is a
 * JSON-RPC message answered with a JSON body, so there are no sessions and GET
 * (the optional server-to-client SSE stream) returns 405.
 *
 * Exposes the hosted tools of the local `openeye-mcp` server under the same
 * names. Images arrive as a URL or base64 instead of a local path. initialize,
 * tools/list and openeye_api_models need no key; the other tools need
 * `Authorization: Bearer oe_...` and are rate limited, charged and logged
 * exactly like /v1 (api/_lib/inference.ts), with endpoint /mcp/<tool>.
 *
 * A 1Profile AW3 access token (ZeusMCP; api/_lib/oneprofile.ts) works in place
 * of a key and acts as the OpenEye user it belongs to; an invalid one is a 401.
 */
import type { IncomingMessage, ServerResponse } from "node:http";
import { requireApiKey, type ApiKeyContext } from "./_lib/api-key-auth.js";
import { DETECT_MODEL, enforceRateLimit, logUsage, models, runDescribe, runDetect, usage, VLM_MODEL, vlmConfigured } from "./_lib/inference.js";
import { loadImage } from "./_lib/image-input.js";
import { applyCors, HttpError, readRawBody, sendJson } from "./_lib/http.js";
import { isOneProfileToken, oneProfileContext } from "./_lib/oneprofile.js";

const SERVER_INFO = { name: "openeye", title: "OpenEye", version: "0.3.1", websiteUrl: "https://openeye.sh" };
// Newest first; we answer with the client's version when we support it.
const PROTOCOL_VERSIONS = ["2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05"];
const INSTRUCTIONS =
  "Hosted vision tools from OpenEye (https://openeye.sh). Pass images as a public http(s) image_url or as image_base64 (JPEG or PNG, under 4 MB). " +
  "openeye_api_models is free and needs no key; the other tools need an OpenEye API key sent as `Authorization: Bearer oe_...` " +
  "(create one at https://openeye.sh/dashboard/settings/api-keys) and detection costs 1 credit per call. " +
  "To run models locally instead, install the local server: uvx --from \"openeye-sh[mcp]\" openeye-mcp.";

/** Vercel caps request bodies at 4.5 MB; base64 inflates an image by a third. */
const MAX_BODY_BYTES = 4.5 * 1024 * 1024;

const imageProps = {
  image_url: { type: "string", description: "Public http(s) URL of a JPEG or PNG image." },
  image_base64: { type: "string", description: "JPEG or PNG bytes, base64 encoded (a data: URL also works). Use instead of image_url." },
};

const TOOLS = [
  {
    name: "openeye_api_detect",
    title: "Detect objects",
    description:
      "Detect objects in an image with RF-DETR Nano on the hosted API. Returns labels, confidences and pixel bounding boxes for the 80 COCO classes. Costs 1 credit.",
    inputSchema: {
      type: "object",
      properties: {
        ...imageProps,
        confidence: { type: "number", minimum: 0, maximum: 1, default: 0.25, description: "Minimum confidence to keep a detection." },
      },
    },
    annotations: { readOnlyHint: true, openWorldHint: true },
  },
  {
    name: "openeye_api_describe",
    title: "Describe a scene",
    description:
      "Describe an image or answer a question about it with a vision-language model on the hosted API. Costs 3 credits.",
    inputSchema: {
      type: "object",
      properties: {
        ...imageProps,
        prompt: { type: "string", description: "Question or instruction about the image.", default: "Describe what you see in this image." },
      },
    },
    annotations: { readOnlyHint: true, openWorldHint: true },
  },
  {
    name: "openeye_api_models",
    title: "List hosted models",
    description: "List the models on the hosted API with their task, credit cost and whether they are available. Free, no key needed.",
    inputSchema: { type: "object", properties: {} },
    annotations: { readOnlyHint: true },
  },
  {
    name: "openeye_api_usage",
    title: "Usage and credits",
    description: "Show your credit balance and hosted API usage (requests and credits by endpoint and day).",
    inputSchema: {
      type: "object",
      properties: { days: { type: "integer", minimum: 1, maximum: 365, default: 30, description: "How many days of history." } },
    },
    annotations: { readOnlyHint: true },
  },
];

interface JsonRpcMessage {
  jsonrpc?: string;
  id?: string | number | null;
  method?: string;
  params?: Record<string, unknown>;
}

type ToolArgs = Record<string, unknown>;

class RpcError extends Error {
  constructor(public code: number, message: string) {
    super(message);
  }
}

/** The bearer value of `Authorization`, if any. */
function bearerToken(req: IncomingMessage) {
  const [scheme, token] = (req.headers.authorization ?? "").split(" ");
  return scheme?.toLowerCase() === "bearer" ? token?.trim() || null : null;
}

async function callTool(req: IncomingMessage, name: string, args: ToolArgs, auth: ApiKeyContext | null) {
  if (name === "openeye_api_models") return models();
  const metered = name === "openeye_api_detect" ? DETECT_MODEL : name === "openeye_api_describe" ? VLM_MODEL : null;
  if (!metered && name !== "openeye_api_usage") throw new RpcError(-32602, `Unknown tool: ${name}`);

  const ctx: ApiKeyContext = auth ?? (await requireApiKey(req));
  if (name === "openeye_api_usage") return usage(ctx, Number(args.days));

  const endpoint = name === "openeye_api_detect" ? "/mcp/detect" : "/mcp/describe";
  try {
    await enforceRateLimit(ctx);
    const image = await loadImage(args);
    return name === "openeye_api_detect"
      ? await runDetect(ctx, image, args.confidence === undefined ? 0.25 : Number(args.confidence), endpoint)
      : await runDescribe(ctx, image, typeof args.prompt === "string" ? args.prompt : undefined, endpoint);
  } catch (err) {
    // Failed calls are logged uncharged so they count toward the rate limit, as in /v1 (429s excepted).
    const status = err instanceof HttpError ? err.status : 500;
    if (status !== 429) await logUsage(ctx, endpoint, metered, 0, null, status);
    throw err;
  }
}

async function dispatch(req: IncomingMessage, msg: JsonRpcMessage, auth: ApiKeyContext | null): Promise<unknown> {
  const params = msg.params ?? {};
  switch (msg.method) {
    case "initialize": {
      const requested = typeof params.protocolVersion === "string" ? params.protocolVersion : "";
      return {
        protocolVersion: PROTOCOL_VERSIONS.includes(requested) ? requested : PROTOCOL_VERSIONS[0],
        capabilities: { tools: { listChanged: false } },
        serverInfo: SERVER_INFO,
        instructions: INSTRUCTIONS,
      };
    }
    case "ping":
      return {};
    case "tools/list":
      // Describe is listed only while a vision-language model is configured, so
      // agents aren't offered a tool that can only answer 503. When it's switched
      // on, add it back to the remote entry in public/.well-known/mcp.json and llms.txt (scripts/prerender.mjs).
      return { tools: vlmConfigured() ? TOOLS : TOOLS.filter((t) => t.name !== "openeye_api_describe") };
    case "tools/call": {
      const name = typeof params.name === "string" ? params.name : "";
      const args = (params.arguments ?? {}) as ToolArgs;
      try {
        const result = await callTool(req, name, args, auth);
        const structured = Array.isArray(result) ? { models: result } : (result as Record<string, unknown>);
        return { content: [{ type: "text", text: JSON.stringify(result, null, 2) }], structuredContent: structured };
      } catch (err) {
        if (err instanceof RpcError) throw err;
        // Tool failures go back to the model as results it can read and act on.
        let message = err instanceof HttpError ? err.message : "Internal error";
        if (err instanceof HttpError && err.status === 401) {
          message += " Create a key at https://openeye.sh/dashboard/settings/api-keys and add it to this server's headers in your MCP client config.";
        }
        if (!(err instanceof HttpError)) console.error("[api/mcp]", err);
        return { content: [{ type: "text", text: message }], isError: true };
      }
    }
    default:
      throw new RpcError(-32601, `Method not found: ${msg.method}`);
  }
}

/** Returns the response for a request, or null for a notification or a client response. */
async function handleMessage(req: IncomingMessage, msg: JsonRpcMessage, auth: ApiKeyContext | null) {
  if (!msg || typeof msg !== "object" || msg.jsonrpc !== "2.0") {
    return { jsonrpc: "2.0", id: null, error: { code: -32600, message: "Invalid JSON-RPC message" } };
  }
  if (msg.method === undefined || msg.id === undefined) return null;
  try {
    return { jsonrpc: "2.0", id: msg.id, result: await dispatch(req, msg, auth) };
  } catch (err) {
    const code = err instanceof RpcError ? err.code : -32603;
    if (!(err instanceof RpcError)) console.error("[api/mcp]", err);
    return { jsonrpc: "2.0", id: msg.id, error: { code, message: err instanceof RpcError ? err.message : "Internal error" } };
  }
}

export default async function handler(req: IncomingMessage, res: ServerResponse) {
  // Browser-based MCP clients (MCP Inspector, web agents) preflight before POSTing.
  if (applyCors(req, res, "POST")) return;
  if (req.method !== "POST") {
    res.setHeader("Allow", "POST");
    return sendJson(res, 405, {
      error: "This MCP server speaks Streamable HTTP: POST JSON-RPC messages to https://openeye.sh/mcp. It has no SSE stream.",
    });
  }
  // A 1Profile token is checked up front: a bad one is refused at the HTTP level
  // (RFC 6750), not reported as a tool error like a bad API key.
  let auth: ApiKeyContext | null = null;
  const bearer = bearerToken(req);
  if (bearer && isOneProfileToken(bearer)) {
    try {
      auth = await oneProfileContext(req, bearer);
    } catch (err) {
      console.warn("[api/mcp] 1Profile token rejected:", err instanceof Error ? err.message : err);
      res.setHeader("WWW-Authenticate", 'Bearer error="invalid_token", error_description="Invalid 1Profile access token"');
      return sendJson(res, 401, { error: "Invalid 1Profile access token" });
    }
  }

  let body: unknown;
  try {
    body = JSON.parse((await readRawBody(req, MAX_BODY_BYTES)).toString("utf8"));
  } catch (err) {
    if (err instanceof HttpError) return sendJson(res, err.status, { error: err.message });
    return sendJson(res, 400, { jsonrpc: "2.0", id: null, error: { code: -32700, message: "Parse error" } });
  }

  const batch = Array.isArray(body);
  const messages = (batch ? body : [body]) as JsonRpcMessage[];
  const replies = (await Promise.all(messages.map((m) => handleMessage(req, m, auth)))).filter((r) => r !== null);
  if (replies.length === 0) {
    res.statusCode = 202;
    return res.end();
  }
  sendJson(res, 200, batch ? replies : replies[0]);
}
