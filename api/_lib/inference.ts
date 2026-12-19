/**
 * Metered hosted inference shared by the REST API (api/v1.ts) and the remote
 * MCP server (api/mcp.ts): per-key rate limit, Cred credit charge with refund
 * on failure, and api_usage_log rows, so both surfaces bill the same way.
 *
 * Each endpoint is a TaskDef: `parse` validates options (400 before any
 * charge), `available` says whether its model runs anywhere right now (503
 * before any charge), and `run` does the inference on one image. runTask
 * meters a single call; runBatch meters many with a discount.
 */
import type { ServerResponse } from "node:http";
import { pool } from "./db.js";
import type { ApiKeyContext } from "./api-key-auth.js";
import { BATCH_DISCOUNT, CREDIT_COSTS, deduct, getBalances, refund, type Charge } from "./credits.js";
import { decodeImage, detect, type DecodedImage } from "./yolo.js";
import { estimateDepth } from "./depth.js";
import { gpuInfer } from "./gpu.js";
import { HttpError } from "./http.js";
import {
  CATALOG,
  defaultModel,
  findModel,
  modelsFor,
  providerFor,
  VLM_MODEL,
  vlmConfigured,
  type CatalogEntry,
  type Task,
} from "./catalog.js";

export { models, VLM_MODEL, vlmConfigured } from "./catalog.js";

const RATE_WINDOW_SECONDS = 60;
const MAX_PROMPT_LENGTH = 2000;
const MAX_CLASSES = 32;
const MAX_PROMPTS = 16;
const MAX_TEXTS = 32;
const MAX_TEXT_LENGTH = 1000;
export const MAX_BATCH_ITEMS = 32;
const BATCH_CONCURRENCY = 4;
const DEFAULT_DESCRIBE_PROMPT = "Describe what you see in this image.";

type Fields = Record<string, unknown>;
type Result = Record<string, unknown> & { inference_ms: number };

export interface TaskDef<O = Record<string, unknown>> {
  name: string;
  endpoint: string;
  /** Does the call need an image? "optional" for embed (texts alone are fine). */
  image: true | "optional";
  parse(fields: Fields): O;
  entry(opts: O): CatalogEntry;
  cost(opts: O, hasImage: boolean): number;
  /** `image` is the encoded bytes, `decoded` the same image as RGBA (decoded once, before charging). */
  run(image: Buffer | null, decoded: DecodedImage | null, opts: O): Promise<Result>;
}

/**
 * Counts this key's calls in the last minute (or, without a key, the user's
 * keyless calls); throws 429 when over its limit. Sets X-RateLimit-* on `res` when given.
 */
export async function enforceRateLimit(ctx: ApiKeyContext, res?: ServerResponse) {
  const { rows } = ctx.apiKeyId
    ? await pool.query(
        `select count(*)::int as n from api_usage_log
          where api_key_id = $1 and created_at > now() - make_interval(secs => $2)`,
        [ctx.apiKeyId, RATE_WINDOW_SECONDS],
      )
    : await pool.query(
        `select count(*)::int as n from api_usage_log
          where user_id = $1 and api_key_id is null and created_at > now() - make_interval(secs => $2)`,
        [ctx.userId, RATE_WINDOW_SECONDS],
      );
  const used = rows[0].n as number;
  const remaining = Math.max(0, ctx.rateLimit - used - 1);
  res?.setHeader("X-RateLimit-Limit", String(ctx.rateLimit));
  res?.setHeader("X-RateLimit-Remaining", String(remaining));
  if (used >= ctx.rateLimit) {
    res?.setHeader("Retry-After", String(RATE_WINDOW_SECONDS));
    throw new HttpError(429, `Rate limit exceeded (${ctx.rateLimit} requests per minute)`);
  }
}

/** Best-effort: a logging failure never fails a call the user was charged for. */
export async function logUsage(
  ctx: ApiKeyContext,
  endpoint: string,
  model: string | null,
  credits: number,
  ms: number | null,
  status: number,
) {
  try {
    await pool.query(
      `insert into api_usage_log (api_key_id, user_id, endpoint, model, credits_used, inference_ms, status_code, user_agent)
       values ($1, $2, $3, $4, $5, $6, $7, $8)`,
      [ctx.apiKeyId, ctx.userId, endpoint, model, credits, ms, status, ctx.userAgent],
    );
  } catch (err) {
    console.error("[api/v1] usage log failed", err);
  }
}

const creditUser = (ctx: ApiKeyContext) => ({ id: ctx.userId, email: ctx.email, emailVerified: ctx.emailVerified });

async function charge(ctx: ApiKeyContext, cost: number, reason: string): Promise<Charge> {
  const paid = await deduct(creditUser(ctx), cost, reason);
  if (!paid) {
    throw new HttpError(
      402,
      `Not enough credits: this call costs ${cost}. Buy credits at https://openeye.sh/dashboard/settings/credits`,
    );
  }
  return paid;
}

const round2 = (v: number) => Math.round(v * 100) / 100;

// ── Option parsing ─────────────────────────────────────────────

/** Multipart form fields are strings; JSON-valued options arrive as JSON text there. */
function jsonish(value: unknown, name: string): unknown {
  if (typeof value !== "string") return value;
  try {
    return JSON.parse(value);
  } catch {
    throw new HttpError(400, `${name} must be JSON`);
  }
}

function numberField(fields: Fields, name: string, fallback: number, min: number, max: number) {
  const raw = fields[name];
  if (raw === undefined || raw === null || raw === "") return fallback;
  const value = Number(raw);
  if (!Number.isFinite(value) || value < min || value > max) throw new HttpError(400, `${name} must be between ${min} and ${max}`);
  return value;
}

function optionalString(fields: Fields, name: string, max: number): string | undefined {
  const raw = fields[name];
  if (raw === undefined || raw === null || raw === "") return undefined;
  if (typeof raw !== "string") throw new HttpError(400, `${name} must be a string`);
  if (raw.length > max) throw new HttpError(400, `${name} too long (max ${max} characters)`);
  return raw;
}

/** Validates `model` against the catalog entries for `task`; the default when absent. */
function pickModel(fields: Fields, task: Task): CatalogEntry {
  const id = optionalString(fields, "model", 100);
  if (!id) return defaultModel(task);
  const entry = findModel(id);
  if (!entry || entry.task !== task) {
    const ids = modelsFor(task).map((m) => m.id);
    throw new HttpError(400, `Unknown model "${id}" for ${defaultModel(task).endpoint}. Choose one of: ${ids.join(", ")}`);
  }
  return entry;
}

const unit = (v: unknown) => typeof v === "number" && Number.isFinite(v) && v >= 0 && v <= 1;

function parseBoxes(raw: unknown) {
  if (raw === undefined || raw === null || raw === "") return [];
  const boxes = jsonish(raw, "boxes");
  if (!Array.isArray(boxes) || boxes.length > MAX_PROMPTS) throw new HttpError(400, `boxes must be an array of at most ${MAX_PROMPTS} {x, y, w, h}`);
  return boxes.map((b) => {
    const { x, y, w, h } = (b ?? {}) as Record<string, unknown>;
    if (![x, y, w, h].every(unit) || (w as number) <= 0 || (h as number) <= 0) {
      throw new HttpError(400, "Each box needs x, y, w, h normalized to 0-1 (same as detect bboxes)");
    }
    return { x: x as number, y: y as number, w: w as number, h: h as number };
  });
}

function parsePoints(raw: unknown) {
  if (raw === undefined || raw === null || raw === "") return [];
  const points = jsonish(raw, "points");
  if (!Array.isArray(points) || points.length > MAX_PROMPTS) throw new HttpError(400, `points must be an array of at most ${MAX_PROMPTS} {x, y, label}`);
  return points.map((p) => {
    const { x, y, label = 1 } = (p ?? {}) as Record<string, unknown>;
    if (!unit(x) || !unit(y) || (label !== 0 && label !== 1)) {
      throw new HttpError(400, "Each point needs x, y normalized to 0-1 and label 1 (foreground) or 0 (background)");
    }
    return { x: x as number, y: y as number, label: label as number };
  });
}

function parseTexts(fields: Fields): string[] {
  const texts: string[] = [];
  if (fields.texts !== undefined && fields.texts !== null && fields.texts !== "") {
    const list = jsonish(fields.texts, "texts");
    if (!Array.isArray(list)) throw new HttpError(400, "texts must be an array of strings");
    texts.push(...(list as unknown[]).map((t) => {
      if (typeof t !== "string" || !t.trim()) throw new HttpError(400, "texts must be non-empty strings");
      return t;
    }));
  }
  const single = optionalString(fields, "text", MAX_TEXT_LENGTH);
  if (single) texts.push(single);
  if (texts.length > MAX_TEXTS) throw new HttpError(400, `At most ${MAX_TEXTS} texts per call`);
  if (texts.some((t) => t.length > MAX_TEXT_LENGTH)) throw new HttpError(400, `Each text must be at most ${MAX_TEXT_LENGTH} characters`);
  return texts;
}

/** Throws 503 (before any charge) unless `entry` runs somewhere right now. */
function provider(entry: CatalogEntry) {
  const p = providerFor(entry);
  if (!p) throw new HttpError(503, `${entry.name} (${entry.id}) isn't available on the hosted API yet. See GET /v1/models.`);
  return p;
}

// ── Tasks ──────────────────────────────────────────────────────

interface DetectOpts {
  entry: CatalogEntry;
  confidence: number;
  prompt?: string;
  classes?: string[];
  /** The model the caller named, echoed in the result; the default keeps the old "yolov8". */
  label: string;
}

const detectTask: TaskDef<DetectOpts> = {
  name: "detect",
  endpoint: "/v1/detect",
  image: true,
  parse(fields) {
    const prompt = optionalString(fields, "prompt", MAX_PROMPT_LENGTH);
    if (prompt) {
      const classes = [...new Set(prompt.split(/[,.;\n]/).map((c) => c.trim()).filter(Boolean))];
      if (!classes.length) throw new HttpError(400, "prompt must name at least one thing to find, e.g. \"red car, dog\"");
      if (classes.length > MAX_CLASSES) throw new HttpError(400, `prompt may name at most ${MAX_CLASSES} things`);
      const entry = pickModel(fields, "grounded-detection");
      return { entry, label: entry.id, prompt, classes, confidence: numberField(fields, "confidence", 0.1, 0, 1) };
    }
    const entry = pickModel(fields, "detection");
    const named = optionalString(fields, "model", 100);
    return { entry, label: named ? entry.id : "yolov8", confidence: numberField(fields, "confidence", 0.25, 0, 1) };
  },
  entry: (o) => o.entry,
  cost: (o) => (o.classes ? CREDIT_COSTS.detect_grounded : CREDIT_COSTS.detect),
  async run(bytes, img, o) {
    const where = provider(o.entry);
    if (o.classes) {
      const r = await gpuInfer<Result>("grounded_detect", bytes, { classes: o.classes, confidence: o.confidence, model: o.entry.id });
      return { ...r, model: o.entry.id, prompt: o.prompt, classes: o.classes };
    }
    if (where === "gpu") {
      const r = await gpuInfer<Result>("detect", bytes, { model: o.entry.id === "yolov8" ? "yolov8n" : o.entry.id, confidence: o.confidence });
      return { ...r, model: o.label };
    }
    const image = img!;
    const { objects, inferenceMs } = await detect(image, o.confidence, o.entry.file);
    return { model: o.label, objects, image: size(image), inference_ms: round2(inferenceMs) };
  },
};

const size = (img: DecodedImage) => ({ width: img.width, height: img.height });

async function openRouter(bytes: Buffer, prompt: string, maxTokens: number) {
  const mime = bytes[0] === 0x89 ? "image/png" : "image/jpeg";
  const upstream = await fetch("https://openrouter.ai/api/v1/chat/completions", {
    method: "POST",
    headers: {
      Authorization: `Bearer ${process.env.OPENROUTER_API_KEY}`,
      "Content-Type": "application/json",
      "HTTP-Referer": "https://openeye.sh",
      "X-Title": "OpenEye",
    },
    body: JSON.stringify({
      model: VLM_MODEL,
      messages: [
        {
          role: "user",
          content: [
            { type: "text", text: prompt },
            { type: "image_url", image_url: { url: `data:${mime};base64,${bytes.toString("base64")}` } },
          ],
        },
      ],
      max_tokens: maxTokens,
    }),
  });
  if (!upstream.ok) throw new HttpError(502, `Vision model request failed (${upstream.status})`);
  const data = (await upstream.json()) as { choices?: { message?: { content?: string } }[] };
  return data.choices?.[0]?.message?.content?.trim() ?? "";
}

const describeTask: TaskDef<{ prompt: string }> = {
  name: "describe",
  endpoint: "/v1/describe",
  image: true,
  parse(fields) {
    if (!vlmConfigured()) throw new HttpError(503, "Scene description isn't enabled on the hosted API yet");
    return { prompt: optionalString(fields, "prompt", MAX_PROMPT_LENGTH) ?? DEFAULT_DESCRIBE_PROMPT };
  },
  entry: () => findModel("qwen2.5-vl")!,
  cost: () => CREDIT_COSTS.describe,
  async run(bytes, img, o) {
    const image = img!;
    const start = performance.now();
    const description = await openRouter(bytes!, o.prompt, 512);
    return { model: VLM_MODEL, description, image: size(image), inference_ms: round2(performance.now() - start) };
  },
};

const depthTask: TaskDef<{ entry: CatalogEntry }> = {
  name: "depth",
  endpoint: "/v1/depth",
  image: true,
  parse: (fields) => ({ entry: pickModel(fields, "depth") }),
  entry: (o) => o.entry,
  cost: () => CREDIT_COSTS.depth,
  async run(bytes, img, o) {
    if (provider(o.entry) === "gpu") return { ...(await gpuInfer<Result>("depth", bytes, {})), model: o.entry.id };
    const image = img!;
    const { png, size: map, stats, inferenceMs } = await estimateDepth(image, o.entry.file);
    return {
      model: o.entry.id,
      depth_map: png.toString("base64"),
      depth_map_format: "png",
      depth_map_width: map.width,
      depth_map_height: map.height,
      encoding: "8-bit grayscale, brighter = closer (relative inverse depth, min-max normalized)",
      stats,
      image: size(image),
      width: image.width,
      height: image.height,
      inference_ms: round2(inferenceMs),
    };
  },
};

interface SegmentOpts {
  entry: CatalogEntry;
  boxes: { x: number; y: number; w: number; h: number }[];
  points: { x: number; y: number; label: number }[];
}

const segmentTask: TaskDef<SegmentOpts> = {
  name: "segment",
  endpoint: "/v1/segment",
  image: true,
  parse: (fields) => ({ entry: pickModel(fields, "segmentation"), boxes: parseBoxes(fields.boxes), points: parsePoints(fields.points) }),
  entry: (o) => o.entry,
  cost: () => CREDIT_COSTS.segment,
  async run(bytes, img, o) {
    provider(o.entry);
    const r = await gpuInfer<Result>("segment", bytes, { model: o.entry.id, boxes: o.boxes, points: o.points });
    return { ...r, model: o.entry.id };
  },
};

const OCR_PROMPT =
  "Transcribe every piece of text in this image exactly as written, one line of text per output line, top to bottom. " +
  "Output only the text, with no commentary. If there is no text, output nothing.";

const ocrTask: TaskDef<{ entry: CatalogEntry }> = {
  name: "ocr",
  endpoint: "/v1/ocr",
  image: true,
  parse: (fields) => ({ entry: pickModel(fields, "ocr") }),
  entry: (o) => o.entry,
  cost: () => CREDIT_COSTS.ocr,
  async run(bytes, img, o) {
    const where = provider(o.entry);
    const image = img!;
    if (where === "gpu") return { ...(await gpuInfer<Result>("ocr", bytes, { model: o.entry.id })), model: o.entry.id };
    // Fallback without the GPU host: the vision-language model reads the text (no boxes or confidences).
    const start = performance.now();
    const text = await openRouter(bytes!, OCR_PROMPT, 2048);
    const lines = text.split("\n").map((l) => l.trim()).filter(Boolean);
    return {
      model: VLM_MODEL,
      text: lines.join("\n"),
      lines: lines.map((l) => ({ text: l, confidence: null, bbox: null })),
      image: size(image),
      inference_ms: round2(performance.now() - start),
    };
  },
};

const embedTask: TaskDef<{ entry: CatalogEntry; texts: string[] }> = {
  name: "embed",
  endpoint: "/v1/embed",
  image: "optional",
  parse: (fields) => ({ entry: pickModel(fields, "embedding"), texts: parseTexts(fields) }),
  entry: (o) => o.entry,
  cost: (o, hasImage) => CREDIT_COSTS.embed * (o.texts.length + (hasImage ? 1 : 0)),
  async run(bytes, img, o) {
    provider(o.entry);
    const r = await gpuInfer<Result>("embed", bytes, { model: o.entry.id, texts: o.texts });
    return { ...r, model: o.entry.id };
  },
};

export const TASKS = {
  detect: detectTask,
  describe: describeTask,
  depth: depthTask,
  segment: segmentTask,
  ocr: ocrTask,
  embed: embedTask,
} as Record<string, TaskDef<unknown>>;

export type TaskName = keyof typeof TASKS;

/** Validates a call before anything is loaded or charged: options (400) and model availability (503). */
export function prepareTask(task: TaskDef<unknown>, fields: Fields) {
  const opts = task.parse(fields);
  provider(task.entry(opts));
  return opts;
}

/**
 * One metered call: charge, run, log; refund if the run fails. The caller has
 * rate limited, and has validated with prepareTask when `opts` is passed.
 */
export async function runTask(
  ctx: ApiKeyContext,
  task: TaskDef<unknown>,
  image: Buffer | null,
  fields: Fields,
  endpoint = task.endpoint,
  opts: unknown = prepareTask(task, fields),
) {
  if (task.image === true && !image) throw new HttpError(400, "Missing image");
  const cost = task.cost(opts, Boolean(image));
  if (cost <= 0) throw new HttpError(400, "Pass an image or texts to embed");
  // A bad upload shouldn't cost anything: decode before charging (cheap next to inference).
  const decoded = image ? decodeImage(image) : null;
  const model = task.entry(opts).id;
  const paid = await charge(ctx, cost, `OpenEye API ${endpoint}`);
  let result: Result;
  try {
    result = await task.run(image, decoded, opts);
  } catch (err) {
    await refund(creditUser(ctx), cost, `Refund: ${endpoint} failed`, paid);
    throw err;
  }
  await logUsage(ctx, endpoint, String(result.model ?? model), cost, result.inference_ms ?? null, 200);
  return { ...result, credits_used: cost };
}

/** Object detection on an encoded JPEG/PNG. `endpoint` is what api_usage_log records. */
export function runDetect(ctx: ApiKeyContext, bytes: Buffer, confidence: number, endpoint = "/v1/detect", extra: Fields = {}) {
  return runTask(ctx, detectTask as TaskDef<unknown>, bytes, { ...extra, confidence }, endpoint);
}

/** Scene description on an encoded JPEG/PNG. `endpoint` is what api_usage_log records. */
export function runDescribe(ctx: ApiKeyContext, bytes: Buffer, prompt: string | undefined, endpoint = "/v1/describe") {
  return runTask(ctx, describeTask as TaskDef<unknown>, bytes, { prompt }, endpoint);
}

// ── Batch ──────────────────────────────────────────────────────

export type ImageLoader = (fields: Fields) => Promise<Buffer | null>;

const hasImageInput = (f: Fields) => Boolean(f.image_url || f.image_base64 || f.upload_id);

/**
 * POST /v1/batch: one task over many images. Every item is validated first;
 * the discounted price of the valid ones is charged up front and the share of
 * items that then fail is refunded. Item failures come back in `results`.
 */
export async function runBatch(ctx: ApiKeyContext, body: Fields, loadImage: ImageLoader) {
  const taskName = body.task;
  const task = typeof taskName === "string" ? TASKS[taskName] : undefined;
  if (!task) throw new HttpError(400, `task must be one of: ${Object.keys(TASKS).join(", ")}`);
  const items = body.items;
  if (!Array.isArray(items) || items.length === 0) throw new HttpError(400, "items must be a non-empty array");
  if (items.length > MAX_BATCH_ITEMS) throw new HttpError(400, `At most ${MAX_BATCH_ITEMS} items per batch`);
  const { task: _t, items: _i, ...shared } = body;

  type Planned = { index: number; fields: Fields; opts: unknown; cost: number } | { index: number; error: HttpError };
  const planned: Planned[] = items.map((item, index) => {
    if (!item || typeof item !== "object" || Array.isArray(item)) return { index, error: new HttpError(400, "Each item must be an object") };
    const fields = { ...shared, ...(item as Fields) };
    try {
      const opts = prepareTask(task, fields);
      const withImage = hasImageInput(fields);
      if (task.image === true && !withImage) throw new HttpError(400, "Each item needs image_url, image_base64 or upload_id");
      const cost = task.cost(opts, withImage);
      if (cost <= 0) throw new HttpError(400, "Nothing to process in this item");
      return { index, fields, opts, cost };
    } catch (err) {
      return { index, error: err instanceof HttpError ? err : new HttpError(400, String(err)) };
    }
  });

  const discounted = (full: number) => Math.ceil(full * (1 - BATCH_DISCOUNT));
  const runnable = planned.filter((p): p is Extract<Planned, { cost: number }> => "cost" in p);
  const fullPrice = runnable.reduce((s, p) => s + p.cost, 0);
  const upfront = discounted(fullPrice);
  const model = runnable.length ? task.entry(runnable[0].opts).id : null;
  const paid = upfront > 0 ? await charge(ctx, upfront, `OpenEye API /v1/batch (${task.name} x${runnable.length})`) : null;

  const start = performance.now();
  const results: Record<string, unknown>[] = new Array(items.length);
  const succeeded: number[] = [];
  for (const p of planned) {
    if ("error" in p) results[p.index] = { index: p.index, ok: false, status: p.error.status, error: p.error.message };
  }
  let next = 0;
  const worker = async () => {
    while (next < runnable.length) {
      const p = runnable[next++];
      try {
        const image = await loadImage(p.fields);
        if (!image && task.image === true) throw new HttpError(400, "Missing image");
        const result = await task.run(image, image ? decodeImage(image) : null, p.opts);
        results[p.index] = { index: p.index, ok: true, status: 200, result };
        succeeded.push(p.cost);
      } catch (err) {
        const status = err instanceof HttpError ? err.status : 500;
        if (!(err instanceof HttpError)) console.error("[api/v1] batch item failed", err);
        results[p.index] = { index: p.index, ok: false, status, error: err instanceof HttpError ? err.message : "Internal error" };
      }
    }
  };
  await Promise.all(Array.from({ length: Math.min(BATCH_CONCURRENCY, runnable.length) }, worker));

  const okFull = succeeded.reduce((s, c) => s + c, 0);
  const final = discounted(okFull);
  if (paid && upfront > final) {
    await refund(creditUser(ctx), upfront - final, `Refund: /v1/batch items failed`, paid);
  }
  await logUsage(ctx, "/v1/batch", model, final, round2(performance.now() - start), 200);
  return {
    task: task.name,
    results,
    succeeded: succeeded.length,
    failed: items.length - succeeded.length,
    credits_used: final,
    credits_full_price: okFull,
  };
}

// ── Usage ──────────────────────────────────────────────────────

export async function usage(ctx: ApiKeyContext, requestedDays: number) {
  const days = Math.min(Math.max(requestedDays || 30, 1), 365);
  const [{ rows: totals }, { rows: breakdown }, { rows: byDay }] = await Promise.all([
    pool.query(
      `select count(*)::int as requests, coalesce(sum(credits_used), 0)::int as credits
         from api_usage_log where user_id = $1 and status_code = 200 and created_at > now() - make_interval(days => $2)`,
      [ctx.userId, days],
    ),
    pool.query(
      `select l.api_key_id, k.name, k.key_prefix, l.endpoint,
              count(*) filter (where l.status_code between 200 and 299)::int as requests,
              coalesce(sum(l.credits_used), 0)::int as credits,
              count(*) filter (where l.status_code not between 200 and 299)::int as errors
         from api_usage_log l left join api_keys k on k.id = l.api_key_id
        where l.user_id = $1 and l.created_at > now() - make_interval(days => $2)
        group by 1, 2, 3, 4`,
      [ctx.userId, days],
    ),
    pool.query(
      `select to_char(created_at, 'YYYY-MM-DD') as day, sum(credits_used)::int as credits from api_usage_log
        where user_id = $1 and status_code = 200 and created_at > now() - make_interval(days => $2) group by 1 order by 1`,
      [ctx.userId, days],
    ),
  ]);
  type Counts = { requests: number; credits: number; errors: number };
  const endpoints: Record<string, Counts> = {};
  const keys = new Map<string, { api_key_id: string | null; name: string | null; key_prefix: string | null } & Counts & { by_endpoint: Record<string, { requests: number; credits: number }> }>();
  for (const r of breakdown) {
    const e = (endpoints[r.endpoint] ??= { requests: 0, credits: 0, errors: 0 });
    e.requests += r.requests;
    e.credits += r.credits;
    e.errors += r.errors;
    const id = (r.api_key_id as string | null) ?? null;
    let k = keys.get(String(id));
    if (!k) {
      k = { api_key_id: id, name: r.name ?? null, key_prefix: r.key_prefix ?? null, requests: 0, credits: 0, errors: 0, by_endpoint: {} };
      keys.set(String(id), k);
    }
    k.requests += r.requests;
    k.credits += r.credits;
    k.errors += r.errors;
    const ke = (k.by_endpoint[r.endpoint] ??= { requests: 0, credits: 0 });
    ke.requests += r.requests;
    ke.credits += r.credits;
  }
  const balances = await getBalances(creditUser(ctx)).catch(() => null);
  const balance = balances?.app ?? null;
  return {
    balance,
    credits_remaining: balance,
    // Electrum (the credit shared by AW3 apps), shown apart from OpenEye credits; null when off.
    electrum_balance: balances?.electrum ?? null,
    total_requests: totals[0].requests,
    total_calls: totals[0].requests,
    total_credits_used: totals[0].credits,
    credits_used: totals[0].credits,
    by_endpoint: Object.fromEntries(Object.entries(endpoints).filter(([, c]) => c.requests > 0).map(([e, c]) => [e, c.requests])),
    endpoints,
    by_api_key: [...keys.values()].sort((a, b) => b.credits - a.credits || b.requests - a.requests),
    current_api_key_id: ctx.apiKeyId,
    daily_credits: Object.fromEntries(byDay.map((r) => [r.day, r.credits])),
    truncated: false,
  };
}

/** For the OpenAPI document and index: which catalog tasks have at least one model available. */
export const taskAvailable = (task: Task) => CATALOG.some((m) => m.task === task && providerFor(m) !== null);
