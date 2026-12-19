/**
 * Official TypeScript client for the OpenEye hosted vision API (https://openeye.sh/v1).
 * Zero dependencies: uses the global fetch (or one you pass), FormData and Blob.
 */
import type {
  BatchResult,
  BatchTask,
  BBox,
  DepthResult,
  DescribeResult,
  DetectResult,
  EmbedResult,
  Model,
  OcrResult,
  Point,
  SegmentResult,
  Upload,
  Usage,
} from "./types.js";

export type * from "./types.js";

export const VERSION = "0.1.0";
export const DEFAULT_BASE_URL = "https://openeye.sh";
/** Images at or above this size go through POST /v1/uploads instead of the request body. */
export const MAX_INLINE_BYTES = 4 * 1024 * 1024;
/** Largest image the API accepts through imageUrl / uploadId. */
export const MAX_UPLOAD_BYTES = 20 * 1024 * 1024;
const RETRY_STATUSES = new Set([429, 502, 503, 504]);
const MAX_RETRY_DELAY_MS = 30_000;

export type FetchLike = (input: string, init: RequestInit) => Promise<Response>;
/** Image bytes. Strings are not accepted here: pass URLs as `imageUrl`. */
export type ImageData = Blob | Uint8Array | ArrayBuffer;

export interface ClientOptions {
  /** Defaults to process.env.OPENEYE_API_KEY when available. */
  apiKey?: string;
  /** Defaults to https://openeye.sh (or process.env.OPENEYE_BASE_URL). */
  baseUrl?: string;
  fetch?: FetchLike;
  /** Per-request timeout. Default 60 000 ms. */
  timeoutMs?: number;
  /** Retries for GETs and POSTs with an idempotency key. Default 2. */
  maxRetries?: number;
  /** Override how the client waits between retries (tests). */
  sleep?: (ms: number) => Promise<void>;
}

export interface ImageSource {
  image?: ImageData;
  imageUrl?: string;
  uploadId?: string;
  /** Sent as the Idempotency-Key header: within 24 h the server replays instead of charging again. */
  idempotencyKey?: string;
  signal?: AbortSignal;
}

export interface DetectOptions extends ImageSource {
  confidence?: number;
  /** rfdetr-nano (default), rfdetr-small, rfdetr-medium, rfdetr-base; see models(). */
  model?: string;
  /** Open-vocabulary classes, e.g. "red car, dog" (grounded detection, 3 credits). */
  prompt?: string;
}
export type DepthOptions = ImageSource;
export interface DescribeOptions extends ImageSource {
  prompt?: string;
}
export interface SegmentOptions extends ImageSource {
  boxes?: BBox[];
  points?: Point[];
  model?: string;
}
export interface OcrOptions extends ImageSource {
  model?: string;
}
export interface EmbedOptions extends ImageSource {
  texts?: string[];
}

/** One batch item: a URL string, image bytes, or a wire item with per-item overrides. */
export type BatchItem =
  | string
  | ImageData
  | ({ image_url?: string; image_base64?: string; upload_id?: string } & Record<string, unknown>);

export interface BatchOptions {
  /** Shared options for every item, in wire (snake_case) form: confidence, model, prompt, boxes... */
  options?: Record<string, unknown>;
  idempotencyKey?: string;
  signal?: AbortSignal;
}

// ── errors ───────────────────────────────────────────────────

export class OpenEyeError extends Error {
  constructor(
    public readonly status: number,
    message: string,
    public readonly body?: unknown,
    public readonly headers?: Headers,
  ) {
    super(message);
    this.name = new.target.name;
  }
}
/** 400 / 413 / 415 / 422 */
export class BadRequestError extends OpenEyeError {}
/** 401 */
export class AuthenticationError extends OpenEyeError {}
/** 402 */
export class InsufficientCreditsError extends OpenEyeError {}
/** 409: the same Idempotency-Key is still being processed. */
export class ConflictError extends OpenEyeError {}
/** 429 */
export class RateLimitError extends OpenEyeError {
  /** Seconds, when the server sent Retry-After. */
  get retryAfter(): number | null {
    const v = this.headers?.get("retry-after");
    return v == null || Number.isNaN(Number(v)) ? null : Number(v);
  }
}
/** 501 / 503: endpoint, model or feature not enabled on this server. */
export class NotAvailableError extends OpenEyeError {}
/** 500 / 502 / 504 */
export class ServerError extends OpenEyeError {}
/** No HTTP answer (DNS, TLS, timeout, abort). status is 0. */
export class ConnectionError extends OpenEyeError {}

export function errorFor(status: number, message: string, body?: unknown, headers?: Headers): OpenEyeError {
  const Cls =
    status === 401
      ? AuthenticationError
      : status === 402
        ? InsufficientCreditsError
        : status === 409
          ? ConflictError
          : status === 429
            ? RateLimitError
            : status === 501 || status === 503
              ? NotAvailableError
              : status >= 400 && status < 500
                ? BadRequestError
                : ServerError;
  return new Cls(status, message, body, headers);
}

// ── helpers ──────────────────────────────────────────────────

interface Call {
  method: "GET" | "POST";
  path: string;
  query?: Record<string, string>;
  json?: unknown;
  form?: FormData;
  idempotencyKey?: string;
  signal?: AbortSignal;
}

interface Bytes {
  data: Uint8Array;
  type: string;
}

function env(name: string): string | undefined {
  const proc = (globalThis as { process?: { env?: Record<string, string | undefined> } }).process;
  return proc?.env?.[name];
}

export function sniffContentType(data: Uint8Array): string {
  if (data[0] === 0x89 && data[1] === 0x50 && data[2] === 0x4e && data[3] === 0x47) return "image/png";
  if (data[0] === 0xff && data[1] === 0xd8) return "image/jpeg";
  if (data[0] === 0x52 && data[1] === 0x49 && data[8] === 0x57 && data[9] === 0x45) return "image/webp";
  return "application/octet-stream";
}

async function toBytes(image: ImageData): Promise<Bytes> {
  let data: Uint8Array;
  let type = "";
  if (image instanceof Uint8Array) data = image;
  else if (image instanceof ArrayBuffer) data = new Uint8Array(image);
  else if (typeof Blob !== "undefined" && image instanceof Blob) {
    data = new Uint8Array(await image.arrayBuffer());
    type = image.type;
  } else throw new TypeError("image must be a Blob, Uint8Array or ArrayBuffer (pass URLs as imageUrl)");
  if (data.byteLength === 0) throw new TypeError("image is empty");
  if (data.byteLength > MAX_UPLOAD_BYTES) {
    throw new RangeError(`image is ${data.byteLength} bytes; the API accepts at most ${MAX_UPLOAD_BYTES}`);
  }
  return { data, type: type || sniffContentType(data) };
}

function toBase64(data: Uint8Array): string {
  let s = "";
  for (let i = 0; i < data.length; i += 0x8000) s += String.fromCharCode(...data.subarray(i, i + 0x8000));
  return btoa(s);
}

function defined(obj: Record<string, unknown>): Record<string, unknown> {
  return Object.fromEntries(Object.entries(obj).filter(([, v]) => v !== undefined));
}

function formValue(v: unknown): string {
  return typeof v === "object" && v !== null ? JSON.stringify(v) : String(v);
}

function isImageData(v: unknown): v is ImageData {
  return v instanceof Uint8Array || v instanceof ArrayBuffer || (typeof Blob !== "undefined" && v instanceof Blob);
}

const extFor = (type: string) => (type === "image/png" ? "png" : type === "image/webp" ? "webp" : "jpg");

async function errorFromResponse(res: Response, prefix = ""): Promise<OpenEyeError> {
  const text = await res.text().catch(() => "");
  let body: unknown = text;
  try {
    body = text ? JSON.parse(text) : null;
  } catch {
    /* plain text body */
  }
  let message: unknown;
  if (body && typeof body === "object") {
    const b = body as Record<string, unknown>;
    message = b.error ?? b.detail ?? b.message;
  }
  if (typeof message !== "string") message = message !== undefined ? JSON.stringify(message) : text || res.statusText || `HTTP ${res.status}`;
  return errorFor(res.status, `${prefix}${message as string}`, body, res.headers);
}

// ── client ───────────────────────────────────────────────────

export class OpenEye {
  readonly baseUrl: string;
  private readonly apiKey?: string;
  private readonly fetchImpl: FetchLike;
  private readonly timeoutMs: number;
  private readonly maxRetries: number;
  private readonly sleep: (ms: number) => Promise<void>;

  constructor(options: ClientOptions = {}) {
    this.apiKey = options.apiKey ?? env("OPENEYE_API_KEY");
    this.baseUrl = (options.baseUrl ?? env("OPENEYE_BASE_URL") ?? DEFAULT_BASE_URL).replace(/\/+$/, "");
    if (!options.fetch && typeof globalThis.fetch !== "function") throw new Error("No global fetch: pass options.fetch");
    // Wrapped so a later-patched global fetch (polyfills, mocks) is still used.
    this.fetchImpl = options.fetch ?? ((input, init) => globalThis.fetch(input, init));
    this.timeoutMs = options.timeoutMs ?? 60_000;
    this.maxRetries = Math.max(0, options.maxRetries ?? 2);
    this.sleep = options.sleep ?? ((ms) => new Promise((r) => setTimeout(r, ms)));
  }

  // endpoints

  /** Object detection (1 credit); with `prompt`, open-vocabulary detection (3 credits). */
  detect(options: DetectOptions): Promise<DetectResult> {
    const { confidence, model, prompt } = options;
    return this.imageCall("/detect", options, { confidence, model, prompt });
  }

  /** Depth estimation (2 credits): base64 PNG depth map + stats. */
  depth(options: DepthOptions): Promise<DepthResult> {
    return this.imageCall("/depth", options, {});
  }

  /** Scene description / visual Q&A (3 credits). */
  describe(options: DescribeOptions): Promise<DescribeResult> {
    return this.imageCall("/describe", options, { prompt: options.prompt });
  }

  /** SAM 2 segmentation (4 credits). Boxes/points normalized 0-1; none = segment everything. */
  segment(options: SegmentOptions): Promise<SegmentResult> {
    const { boxes, points, model } = options;
    return this.imageCall("/segment", options, { boxes, points, model });
  }

  /** Text recognition (2 credits). */
  ocr(options: OcrOptions): Promise<OcrResult> {
    return this.imageCall("/ocr", options, { model: options.model });
  }

  /** CLIP embeddings for an image and/or texts (1 credit per input). */
  async embed(options: EmbedOptions): Promise<EmbedResult> {
    const hasImage = options.image !== undefined || options.imageUrl !== undefined || options.uploadId !== undefined;
    if (!hasImage && !options.texts?.length) throw new TypeError("embed needs an image and/or texts");
    return this.imageCall("/embed", options, { texts: options.texts }, false);
  }

  /** Runs `task` over up to 32 images at a 20% discount; per-item failures don't fail the call. */
  async batch<K extends BatchTask>(task: K, items: BatchItem[], opts: BatchOptions = {}): Promise<BatchResult<K>> {
    if (!items.length) throw new TypeError("batch needs at least one item");
    const wire: Record<string, unknown>[] = [];
    for (const item of items) {
      if (typeof item === "string") wire.push({ image_url: item });
      else if (isImageData(item)) {
        const bytes = await toBytes(item);
        wire.push(
          bytes.data.byteLength >= MAX_INLINE_BYTES
            ? { upload_id: await this.uploadBytes(bytes, opts.signal) }
            : { image_base64: toBase64(bytes.data) },
        );
      } else wire.push({ ...item });
    }
    return this.request({
      method: "POST",
      path: "/batch",
      json: { task, items: wire, ...defined(opts.options ?? {}) },
      idempotencyKey: opts.idempotencyKey,
      signal: opts.signal,
    });
  }

  /** POST /v1/uploads: a presigned PUT URL for one image of up to 20 MB (free). */
  createUpload(contentType: string, size?: number, signal?: AbortSignal): Promise<Upload> {
    return this.request({ method: "POST", path: "/uploads", json: defined({ content_type: contentType, size }), signal });
  }

  /** Uploads an image (up to 20 MB) and returns its upload_id, usable as `uploadId` for a day. */
  async upload(image: ImageData, contentType?: string, signal?: AbortSignal): Promise<string> {
    const bytes = await toBytes(image);
    return this.uploadBytes({ data: bytes.data, type: contentType ?? bytes.type }, signal);
  }

  /** Model catalog with credit costs and availability (free, no key needed). */
  models(signal?: AbortSignal): Promise<Model[]> {
    return this.request({ method: "GET", path: "/models", signal });
  }

  /** Credit balance and usage, broken down by endpoint and API key. */
  usage(days = 30, signal?: AbortSignal): Promise<Usage> {
    return this.request({ method: "GET", path: "/usage", query: { days: String(days) }, signal });
  }

  // internals

  private async uploadBytes(bytes: Bytes, signal?: AbortSignal): Promise<string> {
    const up = await this.createUpload(bytes.type, bytes.data.byteLength, signal);
    const headers = Object.keys(up.headers ?? {}).length ? up.headers : { "content-type": bytes.type };
    let res: Response;
    try {
      // Presigned URL: no Authorization header.
      res = await this.fetchImpl(up.upload_url, { method: up.method || "PUT", headers, body: bytes.data as BodyInit, signal });
    } catch (err) {
      throw new ConnectionError(0, `Upload failed: ${(err as Error).message}`);
    }
    if (!res.ok) throw await errorFromResponse(res, "Upload failed: ");
    return up.upload_id;
  }

  private async imageCall<T>(path: string, src: ImageSource, options: Record<string, unknown>, imageRequired = true): Promise<T> {
    const count = [src.image, src.imageUrl, src.uploadId].filter((v) => v !== undefined).length;
    if (count > 1) throw new TypeError("Pass only one of image, imageUrl or uploadId");
    if (count === 0 && imageRequired) throw new TypeError("Pass image, imageUrl or uploadId");
    const opts = defined(options);
    const base = { method: "POST" as const, path, idempotencyKey: src.idempotencyKey, signal: src.signal };
    if (src.image !== undefined) {
      const bytes = await toBytes(src.image);
      if (bytes.data.byteLength >= MAX_INLINE_BYTES) {
        const uploadId = await this.uploadBytes(bytes, src.signal);
        return this.request({ ...base, json: { ...opts, upload_id: uploadId } });
      }
      const form = new FormData();
      form.append("file", new Blob([bytes.data as BlobPart], { type: bytes.type }), `image.${extFor(bytes.type)}`);
      for (const [k, v] of Object.entries(opts)) form.append(k, formValue(v));
      return this.request({ ...base, form });
    }
    const json: Record<string, unknown> = { ...opts };
    if (src.imageUrl !== undefined) json.image_url = src.imageUrl;
    if (src.uploadId !== undefined) json.upload_id = src.uploadId;
    return this.request({ ...base, json });
  }

  private retryDelay(attempt: number, res?: Response): number {
    const ra = res?.headers.get("retry-after");
    if (ra && !Number.isNaN(Number(ra))) return Math.min(MAX_RETRY_DELAY_MS, Math.max(0, Number(ra) * 1000));
    return Math.min(MAX_RETRY_DELAY_MS, 500 * 2 ** attempt + Math.random() * 100);
  }

  private async request<T>(call: Call): Promise<T> {
    const url = new URL(`${this.baseUrl}/v1${call.path}`);
    for (const [k, v] of Object.entries(call.query ?? {})) url.searchParams.set(k, v);
    const headers: Record<string, string> = { accept: "application/json" };
    // Browsers refuse to set User-Agent; send a parallel header everywhere.
    headers["x-openeye-client"] = `openeye-client-typescript/${VERSION}`;
    if (typeof window === "undefined") headers["user-agent"] = `openeye-client-typescript/${VERSION}`;
    if (this.apiKey) headers.authorization = `Bearer ${this.apiKey}`;
    if (call.idempotencyKey) headers["idempotency-key"] = call.idempotencyKey;
    let body: BodyInit | undefined;
    if (call.form) body = call.form;
    else if (call.json !== undefined) {
      headers["content-type"] = "application/json";
      body = JSON.stringify(call.json);
    }
    const retryable = call.method === "GET" || Boolean(call.idempotencyKey);

    for (let attempt = 0; ; attempt++) {
      const controller = new AbortController();
      const timer = setTimeout(() => controller.abort(new Error(`timed out after ${this.timeoutMs} ms`)), this.timeoutMs);
      const onAbort = () => controller.abort(call.signal?.reason);
      call.signal?.addEventListener("abort", onAbort, { once: true });
      let res: Response;
      try {
        res = await this.fetchImpl(url.toString(), { method: call.method, headers, body, signal: controller.signal });
      } catch (err) {
        if (retryable && attempt < this.maxRetries && !call.signal?.aborted) {
          await this.sleep(this.retryDelay(attempt));
          continue;
        }
        throw new ConnectionError(0, `Request to ${call.path} failed: ${(err as Error)?.message ?? err}`);
      } finally {
        clearTimeout(timer);
        call.signal?.removeEventListener("abort", onAbort);
      }
      if (RETRY_STATUSES.has(res.status) && retryable && attempt < this.maxRetries) {
        void res.body?.cancel().catch(() => undefined); // free the connection; never block on it
        await this.sleep(this.retryDelay(attempt, res));
        continue;
      }
      if (!res.ok) throw await errorFromResponse(res);
      return (await res.json()) as T;
    }
  }
}

export default OpenEye;
