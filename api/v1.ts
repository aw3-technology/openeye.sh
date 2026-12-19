/**
 * Hosted inference API at https://openeye.sh/v1 (vercel.json rewrites
 * /v1/* here). Same contract as the self-hosted control plane
 * (backend/src/fleet/routers/v1_api.py) and the `openeye api` CLI:
 *
 *   GET  /v1               public index of these endpoints
 *   GET  /v1/openapi.json  public OpenAPI 3.1 document (also /openapi.json)
 *   GET  /v1/models        public model catalog
 *   GET  /v1/usage?days=30 usage by endpoint and API key, credit balance
 *   POST /v1/detect        objects (+ model, or prompt for open-vocabulary detection)
 *   POST /v1/describe      scene description (+ prompt)
 *   POST /v1/depth         depth map PNG + statistics
 *   POST /v1/segment       SAM 2 masks from boxes / points
 *   POST /v1/ocr           text lines
 *   POST /v1/embed         CLIP image / text embeddings
 *   POST /v1/batch         one task over up to 32 images, 20% cheaper
 *   POST /v1/uploads       presigned upload URL for images over 4 MB
 *
 * The image comes as multipart field `file`, as a JSON body with `image_url`,
 * `image_base64` or `upload_id`, or as a raw image/jpeg or image/png body.
 * Which models run where is in api/_lib/catalog.ts; tasks whose model isn't
 * configured answer 503 before charging.
 *
 * Auth: `Authorization: Bearer oe_...` (keys from the dashboard) on everything
 * except the index, /openapi.json and /models. Routing runs first, so unknown
 * paths get 404 and wrong methods 405 without a key. Each inference call is
 * rate limited per key, charged in Cred credits, and logged to api_usage_log,
 * failures included. Metered POSTs honor `Idempotency-Key` (api/_lib/idempotency.ts).
 */
import type { IncomingMessage, ServerResponse } from "node:http";
import { requireApiKey, type ApiKeyContext } from "./_lib/api-key-auth.js";
import { readMultipart } from "./_lib/multipart.js";
import { loadImage, MAX_IMAGE_BYTES } from "./_lib/image-input.js";
import {
  DETECT_MODEL,
  enforceRateLimit,
  logUsage,
  models,
  prepareTask,
  runBatch,
  runTask,
  TASKS,
  usage,
  VLM_MODEL,
  vlmConfigured,
  type TaskDef,
} from "./_lib/inference.js";
import { beginIdempotent, completeIdempotent, fingerprint, idempotencyKey, releaseIdempotent, type Claim } from "./_lib/idempotency.js";
import { createUpload, readUpload } from "./_lib/uploads.js";
import { buildOpenApi } from "./_lib/openapi.js";
import { applyCors, HttpError, handleError, pathSegments, readRawBody, restoreRewrittenUrl, sendJson } from "./_lib/http.js";

/** Vercel caps request bodies at 4.5 MB; base64 inflates an image by a third. */
const MAX_JSON_BYTES = 4.5 * 1024 * 1024;
const UNSUPPORTED_BODY =
  "Send the image as multipart/form-data (field file), as JSON with image_url, image_base64 or upload_id, or as a raw image/jpeg or image/png body";

type Fields = Record<string, unknown>;

/** A request's options and, for multipart / raw bodies, the image bytes it carried. */
interface ParsedRequest {
  fields: Fields;
  inline: Buffer | null;
}

async function readJsonObject(req: IncomingMessage): Promise<Fields> {
  let body: unknown;
  try {
    body = JSON.parse((await readRawBody(req, MAX_JSON_BYTES)).toString("utf8"));
  } catch (err) {
    if (err instanceof HttpError) throw err;
    throw new HttpError(400, "Invalid JSON body");
  }
  if (!body || typeof body !== "object" || Array.isArray(body)) throw new HttpError(400, "JSON body must be an object");
  return body as Fields;
}

/** Reads the body in any accepted format. Query parameters fill options the body doesn't set. */
async function readRequest(req: IncomingMessage, query: URLSearchParams): Promise<ParsedRequest> {
  const fromQuery: Fields = Object.fromEntries([...query.entries()].filter(([k]) => k !== "__path"));
  const type = (req.headers["content-type"] ?? "").split(";")[0].trim().toLowerCase();
  if (type === "multipart/form-data") {
    const form = await readMultipart(req);
    return { fields: { ...fromQuery, ...form.fields }, inline: form.file?.data ?? null };
  }
  if (type === "application/json") return { fields: { ...fromQuery, ...(await readJsonObject(req)) }, inline: null };
  if (type === "image/jpeg" || type === "image/png" || type === "application/octet-stream") {
    const image = await readRawBody(req, MAX_IMAGE_BYTES).catch((err) => {
      throw err instanceof HttpError && err.status === 413
        ? new HttpError(413, "Image must be under 4 MB here; pass image_url or an upload_id (POST /v1/uploads) for larger images")
        : err;
    });
    if (image.length === 0) throw new HttpError(400, "Empty request body");
    return { fields: fromQuery, inline: image };
  }
  if (!type && (req.headers["content-length"] === undefined || req.headers["content-length"] === "0")) {
    return { fields: fromQuery, inline: null };
  }
  throw new HttpError(415, UNSUPPORTED_BODY);
}

/** The request's image, from the body, an upload, a URL or base64; null when there is none and it's optional. */
async function resolveImage(ctx: ApiKeyContext, fields: Fields, inline: Buffer | null, required: boolean): Promise<Buffer | null> {
  if (inline) return inline;
  if (fields.upload_id) return readUpload(ctx, fields.upload_id);
  if (fields.image_url || fields.image_base64 || required) return loadImage(fields);
  return null;
}

/** A response with a status other than 200 and extra headers (idempotent replays). */
class Reply {
  constructor(public status: number, public body: unknown, public headers: Record<string, string> = {}) {}
}

/**
 * Runs `exec` under the request's Idempotency-Key, if any: a stored response
 * is replayed, a new one stored on success, and the claim released on failure.
 * The fingerprint covers the options and inline image bytes, not a multipart
 * boundary, so a client retrying with a fresh boundary still matches.
 */
async function idempotent(req: IncomingMessage, ctx: ApiKeyContext, endpoint: string, parsed: ParsedRequest, exec: () => Promise<unknown>) {
  const key = idempotencyKey(req.headers["idempotency-key"]);
  if (!key) return exec();
  const outcome = await beginIdempotent(ctx, key, endpoint, fingerprint({ endpoint, fields: parsed.fields, inline: parsed.inline ?? null }));
  if ("replay" in outcome) return new Reply(outcome.replay.status, outcome.replay.body, { "Idempotent-Replayed": "true" });
  const claim: Claim = outcome.claim;
  try {
    const result = await exec();
    await completeIdempotent(claim, 200, result);
    return result;
  } catch (err) {
    await releaseIdempotent(claim);
    throw err;
  }
}

/** POST handler for a single-image (or embed) task. */
function taskHandler(task: TaskDef<unknown>): Handler {
  return async (req, ctx, query) => {
    // Check before reading the upload: an unconfigured model is a 503 either way.
    if (task.name === "describe" && !vlmConfigured()) throw new HttpError(503, "Scene description isn't enabled on the hosted API yet");
    const parsed = await readRequest(req, query);
    const opts = prepareTask(task, parsed.fields);
    return idempotent(req, ctx, task.endpoint, parsed, async () => {
      const image = await resolveImage(ctx, parsed.fields, parsed.inline, task.image === true);
      if (task.image === true && !image) throw new HttpError(400, "Missing image: send it in a multipart field named file");
      return runTask(ctx, task, image, parsed.fields, task.endpoint, opts);
    });
  };
}

async function handleBatch(req: IncomingMessage, ctx: ApiKeyContext, query: URLSearchParams) {
  const type = (req.headers["content-type"] ?? "").split(";")[0].trim().toLowerCase();
  if (type !== "application/json") throw new HttpError(415, "Send /v1/batch as JSON: { task, items: [{ image_url | image_base64 | upload_id, ... }] }");
  const parsed: ParsedRequest = { fields: await readJsonObject(req), inline: null };
  return idempotent(req, ctx, "/v1/batch", parsed, () =>
    runBatch(ctx, parsed.fields, (fields) => resolveImage(ctx, fields, null, false)),
  );
}

async function handleUploads(req: IncomingMessage, ctx: ApiKeyContext) {
  const type = (req.headers["content-type"] ?? "").split(";")[0].trim().toLowerCase();
  if (type !== "application/json") throw new HttpError(415, "Send JSON: { content_type: \"image/jpeg\" | \"image/png\", size? }");
  return createUpload(ctx, await readJsonObject(req));
}

const DOCS_URL = "https://openeye.sh/docs/cli-api";

function index() {
  return {
    name: "OpenEye hosted inference API",
    docs: DOCS_URL,
    openapi: "https://openeye.sh/openapi.json",
    auth: "Authorization: Bearer oe_... (create a key at https://openeye.sh/dashboard/settings/api-keys)",
    endpoints: Object.entries(ROUTES).map(([path, r]) => ({
      path: `/v1${path}`,
      methods: Object.keys(r.methods),
      auth: !r.public,
      description: r.description,
    })),
  };
}

export function openapi() {
  return buildOpenApi(Object.keys(ROUTES), { describeEnabled: vlmConfigured() });
}

type Handler = (req: IncomingMessage, ctx: ApiKeyContext, query: URLSearchParams) => Promise<unknown>;

interface Route {
  description: string;
  public?: boolean;
  /** Inference endpoints: rate limited and logged to api_usage_log (model is the default logged on failure). */
  metered?: { model: string };
  methods: Record<string, Handler>;
}

const IMAGE_INPUT = "multipart field file, JSON image_url/image_base64/upload_id, or a raw JPEG/PNG body";

const ROUTES: Record<string, Route> = {
  "": { description: "This index", public: true, methods: { GET: async () => index() } },
  "/openapi.json": {
    description: "OpenAPI 3.1 document for this API",
    public: true,
    methods: { GET: async () => openapi() },
  },
  "/models": { description: "Model catalog with credit costs and availability", public: true, methods: { GET: async () => models() } },
  "/usage": {
    description: "Your usage by endpoint and API key, and your credit balance (?days=30)",
    methods: { GET: (_req, ctx, q) => usage(ctx, Number(q.get("days"))) },
  },
  "/detect": {
    description: `Object detection: ${IMAGE_INPUT} (+ confidence, model; prompt for open-vocabulary detection)`,
    metered: { model: DETECT_MODEL },
    methods: { POST: taskHandler(TASKS.detect) },
  },
  "/describe": {
    description: "Scene description, same image input as /detect (+ prompt)",
    metered: { model: VLM_MODEL },
    methods: { POST: taskHandler(TASKS.describe) },
  },
  "/depth": {
    description: "Monocular depth: base64 PNG depth map (brighter = closer) + statistics",
    metered: { model: "depth-anything-v2" },
    methods: { POST: taskHandler(TASKS.depth) },
  },
  "/segment": {
    description: "SAM 2 segmentation masks from boxes / points (or everything)",
    metered: { model: "sam2" },
    methods: { POST: taskHandler(TASKS.segment) },
  },
  "/ocr": {
    description: "Text recognition: lines with boxes and confidences",
    metered: { model: "rapidocr" },
    methods: { POST: taskHandler(TASKS.ocr) },
  },
  "/embed": {
    description: "CLIP embeddings for an image and/or texts (1 credit per input)",
    metered: { model: "clip-vit-b-32" },
    methods: { POST: taskHandler(TASKS.embed) },
  },
  "/batch": {
    description: "One task over up to 32 images (JSON items), 20% fewer credits, per-item results",
    metered: { model: "batch" },
    methods: { POST: (req, ctx, q) => handleBatch(req, ctx, q) },
  },
  "/uploads": {
    description: "Presigned upload URL for images over 4 MB; pass the upload_id to any image endpoint",
    methods: { POST: (req, ctx) => handleUploads(req, ctx) },
  },
};

function send(res: ServerResponse, value: unknown) {
  if (value instanceof Reply) {
    for (const [k, v] of Object.entries(value.headers)) res.setHeader(k, v);
    return sendJson(res, value.status, value.body);
  }
  return sendJson(res, 200, value);
}

export default async function handler(req: IncomingMessage, res: ServerResponse) {
  restoreRewrittenUrl(req, "/v1");
  if (applyCors(req, res, "GET, HEAD, POST")) return;
  let ctx: ApiKeyContext | null = null;
  let path = "";
  try {
    const { segments, query } = pathSegments(req, "/v1");
    path = segments.length ? `/${segments.join("/")}` : "";
    const route = ROUTES[path];
    if (!route) throw new HttpError(404, `No such endpoint: /v1${path}. See GET /v1 or ${DOCS_URL}`);
    const method = req.method === "HEAD" ? "GET" : (req.method ?? "GET");
    const run = route.methods[method];
    if (!run) {
      res.setHeader("Allow", Object.keys(route.methods).join(", "));
      throw new HttpError(405, `${req.method} isn't supported on /v1${path}. Use ${Object.keys(route.methods).join(" or ")}.`);
    }
    if (route.public) return sendJson(res, 200, await run(req, null as unknown as ApiKeyContext, query));

    ctx = await requireApiKey(req);
    if (route.metered) await enforceRateLimit(ctx, res);
    return send(res, await run(req, ctx, query));
  } catch (err) {
    const metered = ROUTES[path]?.metered;
    const status = err instanceof HttpError ? err.status : 500;
    // A 429 isn't logged: rate-limited retries would otherwise keep the key over its limit.
    if (ctx && metered && status !== 429) {
      await logUsage(ctx, `/v1${path}`, metered.model, 0, null, status);
    }
    handleError(res, err, "api/v1");
  }
}
