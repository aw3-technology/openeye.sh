/**
 * OpenAPI 3.1 description of the hosted /v1 API, served at
 * https://openeye.sh/openapi.json and /v1/openapi.json.
 *
 * api/v1.ts builds it from its own route table, so every route needs an
 * operation here (buildOpenApi throws otherwise, and a test calls it).
 * /describe is left out while it isn't enabled, as the MCP tools/list does.
 */
import { CREDIT_COSTS } from "./credits.js";

const ERROR = { $ref: "#/components/responses/Error" };
const errors = (...codes: number[]) => Object.fromEntries(codes.map((c) => [String(c), ERROR]));

const imageBody = (extra: Record<string, unknown>) => ({
  required: true,
  content: {
    "multipart/form-data": {
      schema: {
        type: "object",
        required: ["file"],
        properties: { file: { type: "string", format: "binary", description: "JPEG or PNG, under 4 MB" }, ...extra },
      },
    },
    "application/json": {
      schema: {
        type: "object",
        description: "Pass image_url or image_base64",
        properties: {
          image_url: { type: "string", format: "uri", description: "Public http(s) image URL (private addresses are refused)" },
          image_base64: { type: "string", description: "Base64 JPEG/PNG bytes; a data: URL prefix is allowed" },
          ...extra,
        },
      },
    },
    "image/jpeg": { schema: { type: "string", format: "binary" } },
    "image/png": { schema: { type: "string", format: "binary" } },
  },
});

const json = (schema: unknown, description = "OK") => ({ description, content: { "application/json": { schema } } });

const metered = (cost: number) => ({
  security: [{ bearer: [] }],
  "x-credits-per-call": cost,
});

const OPERATIONS: Record<string, Record<string, unknown>> = {
  "": {
    get: { operationId: "index", summary: "List the endpoints", security: [], responses: { "200": json({ type: "object" }) } },
  },
  "/openapi.json": {
    get: { operationId: "openapi", summary: "This OpenAPI document", security: [], responses: { "200": json({ type: "object" }) } },
  },
  "/models": {
    get: {
      operationId: "listModels",
      summary: "Model catalog with credit costs",
      security: [],
      responses: { "200": json({ type: "array", items: { $ref: "#/components/schemas/Model" } }) },
    },
  },
  "/usage": {
    get: {
      operationId: "getUsage",
      summary: "Your usage and credit balance",
      security: [{ bearer: [] }],
      parameters: [{ name: "days", in: "query", schema: { type: "integer", minimum: 1, maximum: 365, default: 30 } }],
      responses: { "200": json({ $ref: "#/components/schemas/Usage" }), ...errors(401) },
    },
  },
  "/detect": {
    post: {
      operationId: "detect",
      summary: "Object detection (RF-DETR Nano, 80 COCO classes)",
      description: "confidence may also be passed as a query parameter (needed for raw image bodies).",
      ...metered(CREDIT_COSTS.detect),
      parameters: [{ name: "confidence", in: "query", schema: { type: "number", minimum: 0, maximum: 1, default: 0.25 } }],
      requestBody: imageBody({ confidence: { type: "number", minimum: 0, maximum: 1, default: 0.25 } }),
      responses: { "200": json({ $ref: "#/components/schemas/DetectResult" }), ...errors(400, 401, 402, 413, 415, 429) },
    },
  },
  "/describe": {
    post: {
      operationId: "describe",
      summary: "Scene description / visual Q&A",
      ...metered(CREDIT_COSTS.describe),
      parameters: [{ name: "prompt", in: "query", schema: { type: "string", maxLength: 2000 } }],
      requestBody: imageBody({ prompt: { type: "string", maxLength: 2000, default: "Describe what you see in this image." } }),
      responses: {
        "200": json({ $ref: "#/components/schemas/DescribeResult" }),
        ...errors(400, 401, 402, 413, 415, 429, 502, 503),
      },
    },
  },
  "/depth": {
    post: {
      operationId: "depth",
      summary: "Depth estimation (self-hosted only; returns 501 here)",
      security: [{ bearer: [] }],
      responses: errors(401, 501),
    },
  },
};

const SCHEMAS = {
  Error: { type: "object", required: ["error"], properties: { error: { type: "string" } } },
  Model: {
    type: "object",
    properties: {
      id: { type: "string" },
      name: { type: "string" },
      task: { type: "string", enum: ["detection", "description", "depth"] },
      credits_per_call: { type: "integer" },
      description: { type: "string" },
      available: { type: "boolean" },
    },
  },
  ImageSize: { type: "object", properties: { width: { type: "integer" }, height: { type: "integer" } } },
  Detection: {
    type: "object",
    properties: {
      label: { type: "string" },
      confidence: { type: "number" },
      bbox: {
        type: "object",
        description: "Normalized 0-1, top-left origin",
        properties: { x: { type: "number" }, y: { type: "number" }, w: { type: "number" }, h: { type: "number" } },
      },
    },
  },
  DetectResult: {
    type: "object",
    properties: {
      model: { type: "string" },
      objects: { type: "array", items: { $ref: "#/components/schemas/Detection" } },
      image: { $ref: "#/components/schemas/ImageSize" },
      inference_ms: { type: "number" },
      credits_used: { type: "integer" },
    },
  },
  DescribeResult: {
    type: "object",
    properties: {
      model: { type: "string" },
      description: { type: "string" },
      image: { $ref: "#/components/schemas/ImageSize" },
      inference_ms: { type: "number" },
      credits_used: { type: "integer" },
    },
  },
  Usage: {
    type: "object",
    properties: {
      balance: { type: ["integer", "null"] },
      electrum_balance: { type: ["integer", "null"] },
      total_requests: { type: "integer" },
      total_credits_used: { type: "integer" },
      by_endpoint: { type: "object", additionalProperties: { type: "integer" } },
      daily_credits: { type: "object", additionalProperties: { type: "integer" } },
    },
  },
};

/** The document for the given /v1 route paths ("" is the index). */
export function buildOpenApi(paths: string[], opts: { describeEnabled: boolean }) {
  const out: Record<string, unknown> = {};
  for (const path of paths) {
    const op = OPERATIONS[path];
    if (!op) throw new Error(`api/_lib/openapi.ts has no operation for /v1${path}`);
    if (path === "/describe" && !opts.describeEnabled) continue;
    out[`/v1${path}`] = op;
  }
  return {
    openapi: "3.1.0",
    info: {
      title: "OpenEye hosted inference API",
      version: "1",
      description:
        "Object detection and scene description for agents. Calls cost credits; create a key at https://openeye.sh/dashboard/settings/api-keys. " +
        "Also available as a remote MCP server at https://openeye.sh/mcp.",
    },
    externalDocs: { url: "https://openeye.sh/docs/cli-api" },
    servers: [{ url: "https://openeye.sh" }],
    security: [{ bearer: [] }],
    paths: out,
    components: {
      securitySchemes: { bearer: { type: "http", scheme: "bearer", description: "API key, oe_..." } },
      schemas: SCHEMAS,
      responses: { Error: json({ $ref: "#/components/schemas/Error" }, "Error") },
    },
  };
}
