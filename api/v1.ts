/**
 * Hosted inference API at https://openeye.sh/v1 (vercel.json rewrites
 * /v1/* here). Same contract as the self-hosted control plane
 * (backend/src/fleet/routers/v1_api.py) and the `openeye api` CLI:
 *
 *   GET  /v1          public index of these endpoints
 *   GET  /v1/openapi.json  public OpenAPI 3.1 document (also /openapi.json)
 *   GET  /v1/models   public model catalog
 *   GET  /v1/usage?days=30
 *   POST /v1/detect     image + confidence (form, JSON or query)
 *   POST /v1/describe   image + prompt
 *   POST /v1/depth      not available on the hosted API yet
 *
 * The image comes as multipart field `file`, as a JSON body with `image_url`
 * or `image_base64` (the remote MCP server's arguments), or as a raw
 * image/jpeg or image/png body. The self-hosted control plane
 * (backend/src/fleet/image_input.py) and `openeye serve`
 * (cli/openeye_ai/server/image_input.py) accept the same three forms.
 *
 * Auth: `Authorization: Bearer oe_...` (keys from the dashboard) on everything
 * except the index and /models. Routing runs first, so unknown paths get 404
 * and wrong methods 405 without a key. Each inference call is rate limited per
 * key, charged in Cred credits, and logged to api_usage_log, failures included.
 */
import type { IncomingMessage, ServerResponse } from "node:http";
import { requireApiKey, type ApiKeyContext } from "./_lib/api-key-auth.js";
import { readMultipart } from "./_lib/multipart.js";
import { loadImage, MAX_IMAGE_BYTES } from "./_lib/image-input.js";
import { enforceRateLimit, logUsage, models, runDescribe, runDetect, usage, VLM_MODEL, vlmConfigured } from "./_lib/inference.js";
import { buildOpenApi } from "./_lib/openapi.js";
import { HttpError, handleError, pathSegments, readRawBody, restoreRewrittenUrl, sendJson } from "./_lib/http.js";

/** Vercel caps request bodies at 4.5 MB; base64 inflates an image by a third. */
const MAX_JSON_BYTES = 4.5 * 1024 * 1024;
const UNSUPPORTED_BODY =
  "Send the image as multipart/form-data (field file), as JSON with image_url or image_base64, or as a raw image/jpeg or image/png body";

/** The image and string options of an inference request, whatever its body format. */
async function readImageRequest(req: IncomingMessage): Promise<{ image: Buffer; fields: Record<string, unknown> }> {
  const type = (req.headers["content-type"] ?? "").split(";")[0].trim().toLowerCase();
  if (type === "multipart/form-data") {
    const form = await readMultipart(req);
    if (!form.file) throw new HttpError(400, "Missing image: send it in a multipart field named file");
    return { image: form.file.data, fields: form.fields };
  }
  if (type === "application/json") {
    let body: unknown;
    try {
      body = JSON.parse((await readRawBody(req, MAX_JSON_BYTES)).toString("utf8"));
    } catch (err) {
      if (err instanceof HttpError) throw err;
      throw new HttpError(400, "Invalid JSON body");
    }
    if (!body || typeof body !== "object" || Array.isArray(body)) throw new HttpError(400, "JSON body must be an object");
    const fields = body as Record<string, unknown>;
    return { image: await loadImage(fields), fields };
  }
  if (type === "image/jpeg" || type === "image/png" || type === "application/octet-stream") {
    const image = await readRawBody(req, MAX_IMAGE_BYTES).catch((err) => {
      throw err instanceof HttpError && err.status === 413 ? new HttpError(413, "Image must be under 4 MB") : err;
    });
    if (image.length === 0) throw new HttpError(400, "Empty request body");
    return { image, fields: {} };
  }
  throw new HttpError(415, UNSUPPORTED_BODY);
}

async function handleDetect(req: IncomingMessage, ctx: ApiKeyContext, query: URLSearchParams) {
  const { image, fields } = await readImageRequest(req);
  return runDetect(ctx, image, Number(fields.confidence ?? query.get("confidence") ?? 0.25));
}

async function handleDescribe(req: IncomingMessage, ctx: ApiKeyContext, query: URLSearchParams) {
  // Answer 503 before reading the upload, as runDescribe would after.
  if (!vlmConfigured()) throw new HttpError(503, "Scene description isn't enabled on the hosted API yet");
  const { image, fields } = await readImageRequest(req);
  const prompt: unknown = fields.prompt ?? query.get("prompt") ?? undefined;
  if (prompt !== undefined && typeof prompt !== "string") throw new HttpError(400, "prompt must be a string");
  return runDescribe(ctx, image, prompt as string | undefined);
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
  /** Inference endpoints: rate limited and logged to api_usage_log. */
  metered?: { model: string };
  methods: Record<string, Handler>;
}

const ROUTES: Record<string, Route> = {
  "": { description: "This index", public: true, methods: { GET: async () => index() } },
  "/openapi.json": {
    description: "OpenAPI 3.1 document for this API",
    public: true,
    methods: { GET: async () => openapi() },
  },
  "/models": { description: "Model catalog", public: true, methods: { GET: async () => models() } },
  "/usage": { description: "Your usage and credit balance (?days=30)", methods: { GET: (_req, ctx, q) => usage(ctx, Number(q.get("days"))) } },
  "/detect": {
    description: "Object detection: multipart field file, JSON image_url/image_base64, or a raw JPEG/PNG body (+ confidence)",
    metered: { model: "yolov8" },
    methods: { POST: (req, ctx, q) => handleDetect(req, ctx, q) },
  },
  "/describe": {
    description: "Scene description, same image input as /detect (+ prompt)",
    metered: { model: VLM_MODEL },
    methods: { POST: (req, ctx, q) => handleDescribe(req, ctx, q) },
  },
  "/depth": {
    description: "Depth estimation (self-hosted only for now)",
    methods: {
      POST: async () => {
        throw new HttpError(501, "Depth isn't available on the hosted API yet. Run it with `openeye serve depth-anything`.");
      },
    },
  },
};

export default async function handler(req: IncomingMessage, res: ServerResponse) {
  restoreRewrittenUrl(req, "/v1");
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
    // The spec is public and static, so browser tools (Swagger UI etc.) may read it cross-origin.
    if (path === "/openapi.json") res.setHeader("Access-Control-Allow-Origin", "*");
    if (route.public) return sendJson(res, 200, await run(req, null as unknown as ApiKeyContext, query));

    ctx = await requireApiKey(req);
    if (route.metered) await enforceRateLimit(ctx, res);
    return sendJson(res, 200, await run(req, ctx, query));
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
