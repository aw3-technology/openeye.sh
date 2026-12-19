/**
 * OpenAPI 3.1 description of the hosted /v1 API, served at
 * https://openeye.sh/openapi.json and /v1/openapi.json.
 *
 * api/v1.ts builds it from its own route table, so every route needs an
 * operation here (buildOpenApi throws otherwise, and a test calls it).
 * /describe is left out while it isn't enabled, as the MCP tools/list does.
 * Other endpoints stay listed and answer 503 (no charge) while their model isn't configured.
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
          image_url: {
            type: "string",
            format: "uri",
            description: "Public http(s) image URL, up to 20 MB, answering an image/* content type (private addresses are refused)",
          },
          upload_id: { type: "string", description: "An upload from POST /v1/uploads (images up to 20 MB)" },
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

const IDEMPOTENCY_KEY = {
  name: "Idempotency-Key",
  in: "header",
  required: false,
  description:
    "Retry safely: the same key and request within 24 h replays the stored response (header Idempotent-Replayed: true) without a new charge. 422 if reused for a different request, 409 while the first is running.",
  schema: { type: "string", minLength: 1, maxLength: 255 },
};

const metered = (cost: number) => ({
  security: [{ bearer: [] }],
  "x-credits-per-call": cost,
});

const METERED_ERRORS = [400, 401, 402, 409, 413, 415, 422, 429, 501, 502, 503];

const modelParam = (description: string) => ({ type: "string", description });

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
      summary: "Object detection (RF-DETR, 80 COCO classes) or open-vocabulary detection with prompt",
      description:
        "Options may also be passed as query parameters (needed for raw image bodies). With prompt, detection is open-vocabulary " +
        `(OWLv2) and costs ${CREDIT_COSTS.detect_grounded} credits.`,
      ...metered(CREDIT_COSTS.detect),
      parameters: [
        IDEMPOTENCY_KEY,
        { name: "confidence", in: "query", schema: { type: "number", minimum: 0, maximum: 1, default: 0.25 } },
        { name: "model", in: "query", schema: modelParam("Detection model id from GET /v1/models (default rfdetr-nano)") },
        { name: "prompt", in: "query", schema: { type: "string", maxLength: 2000 } },
      ],
      requestBody: imageBody({
        confidence: { type: "number", minimum: 0, maximum: 1, default: 0.25, description: "Default 0.1 with prompt" },
        model: modelParam("rfdetr-nano (default), rfdetr-small, rfdetr-medium, rfdetr-base; owlv2 with prompt"),
        prompt: { type: "string", maxLength: 2000, description: "Things to find, separated by commas, e.g. \"red car, dog\" (max 32)" },
      }),
      responses: { "200": json({ $ref: "#/components/schemas/DetectResult" }), ...errors(...METERED_ERRORS) },
    },
  },
  "/describe": {
    post: {
      operationId: "describe",
      summary: "Scene description / visual Q&A",
      ...metered(CREDIT_COSTS.describe),
      parameters: [IDEMPOTENCY_KEY, { name: "prompt", in: "query", schema: { type: "string", maxLength: 2000 } }],
      requestBody: imageBody({ prompt: { type: "string", maxLength: 2000, default: "Describe what you see in this image." } }),
      responses: { "200": json({ $ref: "#/components/schemas/DescribeResult" }), ...errors(...METERED_ERRORS) },
    },
  },
  "/depth": {
    post: {
      operationId: "depth",
      summary: "Monocular depth (Depth Anything V2): PNG depth map + statistics",
      description: "503 (no charge) while GET /v1/models lists depth-anything-v2 as unavailable.",
      ...metered(CREDIT_COSTS.depth),
      parameters: [IDEMPOTENCY_KEY],
      requestBody: imageBody({}),
      responses: { "200": json({ $ref: "#/components/schemas/DepthResult" }), ...errors(...METERED_ERRORS) },
    },
  },
  "/segment": {
    post: {
      operationId: "segment",
      summary: "Segmentation masks (SAM 2) from box / point prompts, or everything",
      description: "Coordinates are normalized 0-1, like detect bboxes. In multipart, boxes and points are JSON strings.",
      ...metered(CREDIT_COSTS.segment),
      parameters: [IDEMPOTENCY_KEY],
      requestBody: imageBody({
        boxes: { type: "array", maxItems: 16, items: { $ref: "#/components/schemas/BBox" } },
        points: {
          type: "array",
          maxItems: 16,
          items: {
            type: "object",
            required: ["x", "y"],
            properties: { x: { type: "number" }, y: { type: "number" }, label: { type: "integer", enum: [0, 1], default: 1 } },
          },
        },
        model: modelParam("sam2 (default)"),
      }),
      responses: { "200": json({ $ref: "#/components/schemas/SegmentResult" }), ...errors(...METERED_ERRORS) },
    },
  },
  "/ocr": {
    post: {
      operationId: "ocr",
      summary: "Text recognition (OCR)",
      ...metered(CREDIT_COSTS.ocr),
      parameters: [IDEMPOTENCY_KEY],
      requestBody: imageBody({ model: modelParam("rapidocr (default)") }),
      responses: { "200": json({ $ref: "#/components/schemas/OcrResult" }), ...errors(...METERED_ERRORS) },
    },
  },
  "/embed": {
    post: {
      operationId: "embed",
      summary: "CLIP embeddings for an image and/or texts",
      description: `${CREDIT_COSTS.embed} credit per input (the image counts as one, each text as one). The image is optional when texts are given.`,
      ...metered(CREDIT_COSTS.embed),
      parameters: [IDEMPOTENCY_KEY],
      requestBody: imageBody({
        texts: { type: "array", maxItems: 32, items: { type: "string", maxLength: 1000 } },
        text: { type: "string", maxLength: 1000 },
        model: modelParam("clip-vit-b-32 (default)"),
      }),
      responses: { "200": json({ $ref: "#/components/schemas/EmbedResult" }), ...errors(...METERED_ERRORS) },
    },
  },
  "/batch": {
    post: {
      operationId: "batch",
      summary: "Run one task over up to 32 images with a 20% discount",
      description:
        "Shared options sit beside task and items; an item's own fields override them. Item failures are reported per item " +
        "and refunded; the call itself answers 200.",
      security: [{ bearer: [] }],
      "x-credits-discount": 0.2,
      parameters: [IDEMPOTENCY_KEY],
      requestBody: {
        required: true,
        content: {
          "application/json": {
            schema: {
              type: "object",
              required: ["task", "items"],
              additionalProperties: true,
              properties: {
                task: { type: "string", enum: ["detect", "depth", "describe", "segment", "ocr", "embed"] },
                items: {
                  type: "array",
                  minItems: 1,
                  maxItems: 32,
                  items: {
                    type: "object",
                    additionalProperties: true,
                    properties: { image_url: { type: "string", format: "uri" }, image_base64: { type: "string" }, upload_id: { type: "string" } },
                  },
                },
              },
            },
          },
        },
      },
      responses: { "200": json({ $ref: "#/components/schemas/BatchResult" }), ...errors(400, 401, 402, 409, 415, 422, 429, 501) },
    },
  },
  "/uploads": {
    post: {
      operationId: "createUpload",
      summary: "Presigned URL to upload an image over 4 MB (up to 20 MB)",
      description: "PUT the bytes to upload_url with the returned headers (no Authorization), then pass upload_id to an image endpoint. Uploads expire after a day. Free.",
      security: [{ bearer: [] }],
      requestBody: {
        required: true,
        content: {
          "application/json": {
            schema: {
              type: "object",
              required: ["content_type"],
              properties: { content_type: { type: "string", enum: ["image/jpeg", "image/png"] }, size: { type: "integer", maximum: 20971520 } },
            },
          },
        },
      },
      responses: { "200": json({ $ref: "#/components/schemas/Upload" }), ...errors(400, 401, 413, 415, 503) },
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
      task: {
        type: "string",
        enum: ["detection", "grounded-detection", "description", "depth", "segmentation", "ocr", "embedding"],
      },
      endpoint: { type: "string" },
      credits_per_call: { type: "integer" },
      description: { type: "string" },
      default: { type: "boolean" },
      available: { type: "boolean" },
      provider: { type: ["string", "null"] },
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
      prompt: { type: "string" },
      classes: { type: "array", items: { type: "string" } },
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
  BBox: {
    type: "object",
    description: "Normalized 0-1, top-left origin",
    properties: { x: { type: "number" }, y: { type: "number" }, w: { type: "number" }, h: { type: "number" } },
  },
  DepthResult: {
    type: "object",
    properties: {
      model: { type: "string" },
      depth_map: { type: "string", contentEncoding: "base64", description: "8-bit grayscale PNG, brighter = closer" },
      depth_map_format: { type: "string", enum: ["png"] },
      depth_map_width: { type: "integer" },
      depth_map_height: { type: "integer" },
      encoding: { type: "string" },
      stats: {
        type: "object",
        description: "Raw relative inverse depth (model units)",
        properties: Object.fromEntries(["min", "max", "mean", "median", "p5", "p95"].map((k) => [k, { type: "number" }])),
      },
      image: { $ref: "#/components/schemas/ImageSize" },
      width: { type: "integer" },
      height: { type: "integer" },
      inference_ms: { type: "number" },
      credits_used: { type: "integer" },
    },
  },
  SegmentResult: {
    type: "object",
    properties: {
      model: { type: "string" },
      masks: {
        type: "array",
        items: {
          type: "object",
          properties: {
            bbox: { $ref: "#/components/schemas/BBox" },
            area: { type: "number", description: "Fraction of the image, 0-1" },
            score: { type: "number" },
            mask: { type: "string", contentEncoding: "base64", description: "PNG, 0/255 grayscale, longest side at most 1024 px" },
          },
        },
      },
      image: { $ref: "#/components/schemas/ImageSize" },
      inference_ms: { type: "number" },
      credits_used: { type: "integer" },
    },
  },
  OcrResult: {
    type: "object",
    properties: {
      model: { type: "string" },
      text: { type: "string" },
      lines: {
        type: "array",
        items: {
          type: "object",
          properties: {
            text: { type: "string" },
            confidence: { type: ["number", "null"] },
            bbox: { oneOf: [{ $ref: "#/components/schemas/BBox" }, { type: "null" }] },
          },
        },
      },
      image: { $ref: "#/components/schemas/ImageSize" },
      inference_ms: { type: "number" },
      credits_used: { type: "integer" },
    },
  },
  EmbedResult: {
    type: "object",
    properties: {
      model: { type: "string" },
      dimensions: { type: "integer" },
      embeddings: {
        type: "array",
        items: {
          type: "object",
          properties: {
            type: { type: "string", enum: ["image", "text"] },
            index: { type: "integer" },
            embedding: { type: "array", items: { type: "number" } },
          },
        },
      },
      inference_ms: { type: "number" },
      credits_used: { type: "integer" },
    },
  },
  BatchResult: {
    type: "object",
    properties: {
      task: { type: "string" },
      results: {
        type: "array",
        items: {
          type: "object",
          properties: {
            index: { type: "integer" },
            ok: { type: "boolean" },
            status: { type: "integer" },
            result: { type: "object" },
            error: { type: "string" },
          },
        },
      },
      succeeded: { type: "integer" },
      failed: { type: "integer" },
      credits_used: { type: "integer" },
      credits_full_price: { type: "integer" },
    },
  },
  Upload: {
    type: "object",
    properties: {
      upload_id: { type: "string" },
      upload_url: { type: "string", format: "uri" },
      method: { type: "string", enum: ["PUT"] },
      headers: { type: "object", additionalProperties: { type: "string" } },
      max_bytes: { type: "integer" },
      expires_at: { type: "string", format: "date-time" },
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
      endpoints: {
        type: "object",
        additionalProperties: {
          type: "object",
          properties: { requests: { type: "integer" }, credits: { type: "integer" }, errors: { type: "integer" } },
        },
      },
      by_api_key: {
        type: "array",
        items: {
          type: "object",
          properties: {
            api_key_id: { type: ["string", "null"] },
            name: { type: ["string", "null"] },
            key_prefix: { type: ["string", "null"] },
            requests: { type: "integer" },
            credits: { type: "integer" },
            errors: { type: "integer" },
            by_endpoint: { type: "object", additionalProperties: { type: "object" } },
          },
        },
      },
      current_api_key_id: { type: ["string", "null"] },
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
        "Object detection, open-vocabulary detection, depth, segmentation, OCR, embeddings and scene description for agents. " +
        "Calls cost credits; create a key at https://openeye.sh/dashboard/settings/api-keys. GET /v1/models says which models are available. " +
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
