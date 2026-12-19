// @vitest-environment node
/**
 * The hosted /v1 endpoints added on top of detect/describe: model choice and
 * open-vocabulary detection, depth, segment, OCR, embed, batch, uploads,
 * Idempotency-Key and the usage breakdown. Unconfigured models must answer
 * 503 without charging; validation errors must come before any charge.
 */
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { Readable } from "node:stream";

type Row = Record<string, unknown>;
const idem = new Map<string, Row>();
const usageRows: Row[] = [];

/** A tiny fake of the queries api/v1.ts makes, with a stateful api_idempotency_keys table. */
const query = vi.fn(async (sql: string, params: unknown[] = []): Promise<{ rows: Row[] }> => {
  if (sql.includes("update api_keys")) {
    return { rows: [{ id: "key-1", user_id: "user-1", rate_limit: 60, scopes: ["inference"], email: null }] };
  }
  if (sql.includes("api_idempotency_keys")) {
    const id = `${params[0]}|${params[1]}`;
    if (sql.trimStart().startsWith("delete") && sql.includes("status_code is null")) {
      if (idem.get(id)?.status_code === null) idem.delete(id);
      return { rows: [] };
    }
    if (sql.trimStart().startsWith("delete")) return { rows: [] };
    if (sql.includes("insert into api_idempotency_keys")) {
      if (idem.has(id)) return { rows: [] };
      idem.set(id, { endpoint: params[3], fingerprint: params[4], status_code: null, response: null, age: 0 });
      return { rows: [{ idem_key: params[1] }] };
    }
    if (sql.includes("select endpoint, fingerprint")) return { rows: idem.has(id) ? [{ ...idem.get(id)! }] : [] };
    if (sql.includes("set created_at = now()")) {
      const row = idem.get(id);
      if (!row || row.status_code !== null || (row.age as number) < 120) return { rows: [] };
      row.age = 0;
      return { rows: [{ idem_key: params[1] }] };
    }
    if (sql.includes("set status_code")) {
      Object.assign(idem.get(id)!, { status_code: params[2], response: JSON.parse(params[3] as string) });
      return { rows: [] };
    }
    return { rows: [] };
  }
  if (sql.includes("left join api_keys")) return { rows: usageRows };
  if (sql.includes("to_char(created_at")) return { rows: [] };
  if (sql.includes("count(*)::int as requests")) return { rows: [{ requests: 3, credits: 7 }] };
  return { rows: [{ n: 0 }] };
});
vi.mock("../../../api/_lib/db.js", () => ({ pool: { query } }));
vi.mock("../../../api/_lib/auth.js", () => {
  throw new Error("api/v1.ts must not import Better Auth");
});
const detect = vi.fn(async (_img: unknown, _conf: number, _file?: string) => ({
  objects: [{ label: "cat", confidence: 0.9, bbox: { x: 0, y: 0, w: 1, h: 1 } }],
  inferenceMs: 5,
}));
vi.mock("../../../api/_lib/detector.js", () => ({ decodeImage: vi.fn(() => ({ width: 4, height: 2, data: new Uint8Array(32) })), detect }));
const estimateDepth = vi.fn(async () => ({
  png: Buffer.from("png"),
  size: { width: 4, height: 2 },
  stats: { min: 0, max: 1, mean: 0.5, median: 0.5, p5: 0.1, p95: 0.9 },
  inferenceMs: 9,
}));
vi.mock("../../../api/_lib/depth.js", () => ({ DEPTH_MODEL_FILE: "depth-anything-v2-small.onnx", estimateDepth }));
const deduct = vi.fn(async (_user: unknown, _amount: number, _reason: string) => ({ source: "app" as const }));
const refund = vi.fn(async (_user: unknown, _amount: number, _reason: string, _charge?: unknown) => {});
vi.mock("../../../api/_lib/credits.js", () => ({
  CREDIT_COSTS: { detect: 1, detect_grounded: 3, depth: 2, describe: 3, segment: 4, ocr: 2, embed: 1 },
  BATCH_DISCOUNT: 0.2,
  deduct,
  refund,
  getBalances: vi.fn(async () => ({ app: 10, electrum: null })),
}));
const blob = {
  issueSignedToken: vi.fn(async () => ({ delegationToken: "d", clientSigningToken: "c", validUntil: 0 })),
  presignUrl: vi.fn(async (_token: unknown, _opts: unknown) => ({ presignedUrl: "https://blob.example/put?sig=1" })),
  get: vi.fn(async (_path: string, _opts: unknown) => ({
    statusCode: 200,
    stream: new ReadableStream({
      start(c) {
        c.enqueue(new Uint8Array([0x89, 0x50, 0x4e, 0x47, 1, 2, 3, 4, 5]));
        c.close();
      },
    }),
    blob: { size: 9, contentType: "image/png" },
  })),
};
vi.mock("@vercel/blob", () => blob);

const { default: handler } = await import("../../../api/v1.ts");

function call(method: string, path: string, body?: unknown, headers: Record<string, string> = {}) {
  const raw = body === undefined ? undefined : Buffer.isBuffer(body) ? body : Buffer.from(JSON.stringify(body));
  const req = Readable.from(raw ? [raw] : []) as unknown as import("node:http").IncomingMessage;
  Object.assign(req, {
    method,
    url: `/api/v1?__path=${path}`,
    headers: { authorization: "Bearer oe_test", ...(raw && !Buffer.isBuffer(body) ? { "content-type": "application/json" } : {}), ...headers },
  });
  const res = {
    statusCode: 200,
    body: "",
    headers: {} as Record<string, string>,
    setHeader(k: string, v: string) {
      this.headers[k] = v;
    },
    end(chunk?: string) {
      this.body = chunk ?? "";
    },
  };
  return handler(req, res as unknown as import("node:http").ServerResponse).then(() => ({ ...res, json: res.body ? JSON.parse(res.body) : null }));
}

const PNG_B64 = Buffer.from([0x89, 0x50, 0x4e, 0x47, 0, 0, 0, 0, 0]).toString("base64");
const gpuFetch = vi.fn();

function withGpu(response: (url: string, body: Row) => unknown, status = 200) {
  vi.stubEnv("OPENEYE_GPU_URL", "https://gpu.example.com/");
  vi.stubEnv("OPENEYE_GPU_TOKEN", "secret");
  gpuFetch.mockImplementation(async (url: string, init: RequestInit) =>
    new Response(JSON.stringify(response(url, JSON.parse(String(init.body)))), { status }),
  );
  vi.stubGlobal("fetch", gpuFetch);
}

beforeEach(() => {
  query.mockClear();
  deduct.mockClear();
  refund.mockClear();
  detect.mockClear();
  gpuFetch.mockReset();
  idem.clear();
  usageRows.length = 0;
  vi.stubEnv("OPENEYE_GPU_URL", "");
  vi.stubEnv("OPENEYE_MODEL_BASE_URL", "");
  vi.stubEnv("OPENROUTER_API_KEY", "");
});
afterEach(() => {
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
});

describe("detect model choice", () => {
  it("runs the bundled RF-DETR Nano by default", async () => {
    const res = await call("POST", "detect", { image_base64: PNG_B64 });
    expect(res.statusCode).toBe(200);
    expect(res.json.model).toBe("rfdetr-nano");
    expect(detect.mock.calls[0][2]).toBe("rfdetr-nano.onnx");
  });

  it("rejects an unknown model with the valid ids, before charging", async () => {
    const res = await call("POST", "detect", { image_base64: PNG_B64, model: "yolov8" });
    expect(res.statusCode).toBe(400);
    expect(res.json.error).toMatch(/rfdetr-small/);
    expect(deduct).not.toHaveBeenCalled();
  });

  it("answers 503 without charging for a catalog model that isn't hosted", async () => {
    const res = await call("POST", "detect", { image_base64: PNG_B64, model: "rfdetr-small" });
    expect(res.statusCode).toBe(503);
    expect(deduct).not.toHaveBeenCalled();
  });

  it("runs a non-bundled size on the GPU host when one is configured", async () => {
    withGpu(() => ({ model: "rfdetr-small", objects: [], image: { width: 4, height: 2 }, inference_ms: 3 }));
    const res = await call("POST", "detect", { image_base64: PNG_B64, model: "rfdetr-small", confidence: 0.4 });
    expect(res.statusCode).toBe(200);
    expect(res.json.model).toBe("rfdetr-small");
    const [url, init] = gpuFetch.mock.calls[0];
    expect(url).toBe("https://gpu.example.com/internal/infer/detect");
    expect(init.headers.Authorization).toBe("Bearer secret");
    expect(JSON.parse(init.body).options).toEqual({ model: "rfdetr-small", confidence: 0.4 });
  });

  it("loads a non-bundled size in-function when OPENEYE_MODEL_BASE_URL is set", async () => {
    vi.stubEnv("OPENEYE_MODEL_BASE_URL", "https://models.example.com/onnx");
    const res = await call("POST", "detect", { image_base64: PNG_B64, model: "rfdetr-medium" });
    expect(res.statusCode).toBe(200);
    expect(detect.mock.calls[0][2]).toBe("rfdetr-medium.onnx");
  });

  it("lists every detection size in the catalog", async () => {
    const res = await call("GET", "models");
    const ids = res.json.filter((m: Row) => m.task === "detection").map((m: Row) => m.id);
    expect(ids).toEqual(["rfdetr-nano", "rfdetr-small", "rfdetr-medium", "rfdetr-base"]);
    expect(res.json.some((m: Row) => /yolo/i.test(String(m.id)))).toBe(false);
    const n = res.json.find((m: Row) => m.id === "rfdetr-nano");
    expect(n).toMatchObject({ available: true, default: true, endpoint: "/v1/detect", provider: "onnx" });
    expect(res.json.find((m: Row) => m.id === "sam2").available).toBe(false);
  });
});

describe("grounded detection", () => {
  it("sends the prompt's classes to the GPU host and charges the grounded price", async () => {
    withGpu(() => ({ objects: [{ label: "red car", confidence: 0.5, bbox: { x: 0, y: 0, w: 1, h: 1 } }], image: { width: 4, height: 2 }, inference_ms: 20 }));
    const res = await call("POST", "detect", { image_base64: PNG_B64, prompt: "red car, dog. red car" });
    expect(res.statusCode).toBe(200);
    expect(res.json).toMatchObject({ model: "owlv2", classes: ["red car", "dog"], credits_used: 3 });
    expect(deduct.mock.calls[0][1]).toBe(3);
    expect(JSON.parse(gpuFetch.mock.calls[0][1].body).options).toMatchObject({ classes: ["red car", "dog"], confidence: 0.1 });
  });

  it("is 503 and free without the GPU host", async () => {
    const res = await call("POST", "detect", { image_base64: PNG_B64, prompt: "dog" });
    expect(res.statusCode).toBe(503);
    expect(deduct).not.toHaveBeenCalled();
  });

  it("refunds when the GPU host fails", async () => {
    withGpu(() => ({ detail: "boom" }), 500);
    const res = await call("POST", "detect", { image_base64: PNG_B64, prompt: "dog" });
    expect(res.statusCode).toBe(502);
    expect(deduct).toHaveBeenCalledOnce();
    expect(refund.mock.calls[0][1]).toBe(3);
  });
});

describe("depth", () => {
  it("is 503 and free until the model is configured", async () => {
    const res = await call("POST", "depth", { image_base64: PNG_B64 });
    expect(res.statusCode).toBe(503);
    expect(deduct).not.toHaveBeenCalled();
  });

  it("returns a PNG depth map and statistics in-function", async () => {
    vi.stubEnv("OPENEYE_MODEL_BASE_URL", "https://models.example.com");
    const res = await call("POST", "depth", { image_base64: PNG_B64 });
    expect(res.statusCode).toBe(200);
    expect(res.json).toMatchObject({
      model: "depth-anything-v2",
      depth_map: Buffer.from("png").toString("base64"),
      depth_map_format: "png",
      depth_map_width: 4,
      stats: { min: 0, max: 1 },
      width: 4,
      height: 2,
      credits_used: 2,
    });
  });
});

describe("segment / ocr / embed", () => {
  it("validates segment prompts before charging", async () => {
    withGpu(() => ({}));
    const res = await call("POST", "segment", { image_base64: PNG_B64, boxes: [{ x: 0, y: 0, w: 2, h: 1 }] });
    expect(res.statusCode).toBe(400);
    expect(deduct).not.toHaveBeenCalled();
    expect(gpuFetch).not.toHaveBeenCalled();
  });

  it("forwards boxes and points (JSON strings in multipart) to the GPU host", async () => {
    withGpu(() => ({ masks: [], image: { width: 4, height: 2 }, inference_ms: 1 }));
    const boundary = "xyz";
    const parts = [
      `--${boundary}\r\nContent-Disposition: form-data; name="boxes"\r\n\r\n[{"x":0.1,"y":0.1,"w":0.5,"h":0.5}]\r\n`,
      `--${boundary}\r\nContent-Disposition: form-data; name="points"\r\n\r\n[{"x":0.2,"y":0.3,"label":0}]\r\n`,
      `--${boundary}\r\nContent-Disposition: form-data; name="file"; filename="a.png"\r\nContent-Type: image/png\r\n\r\n`,
    ];
    const body = Buffer.concat([Buffer.from(parts.join("")), Buffer.from(PNG_B64, "base64"), Buffer.from(`\r\n--${boundary}--\r\n`)]);
    const res = await call("POST", "segment", body, { "content-type": `multipart/form-data; boundary=${boundary}` });
    expect(res.statusCode).toBe(200);
    expect(res.json.credits_used).toBe(4);
    const sent = JSON.parse(gpuFetch.mock.calls[0][1].body);
    expect(sent.options.boxes).toEqual([{ x: 0.1, y: 0.1, w: 0.5, h: 0.5 }]);
    expect(sent.options.points).toEqual([{ x: 0.2, y: 0.3, label: 0 }]);
    expect(sent.image_base64).toBe(PNG_B64);
  });

  it("falls back to the vision-language model for OCR (no boxes)", async () => {
    vi.stubEnv("OPENROUTER_API_KEY", "sk-test");
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => new Response(JSON.stringify({ choices: [{ message: { content: "EXIT\n\n  Platform 9 " } }] }))),
    );
    const res = await call("POST", "ocr", { image_base64: PNG_B64 });
    expect(res.statusCode).toBe(200);
    expect(res.json.text).toBe("EXIT\nPlatform 9");
    expect(res.json.lines).toEqual([
      { text: "EXIT", confidence: null, bbox: null },
      { text: "Platform 9", confidence: null, bbox: null },
    ]);
    expect(res.json.credits_used).toBe(2);
  });

  it("embeds texts without an image and charges per input", async () => {
    withGpu(() => ({ dimensions: 512, embeddings: [], inference_ms: 2 }));
    const res = await call("POST", "embed", { texts: ["a dog", "a cat"], text: "a bird" });
    expect(res.statusCode).toBe(200);
    expect(res.json.credits_used).toBe(3);
    const sent = JSON.parse(gpuFetch.mock.calls[0][1].body);
    expect(sent.image_base64).toBeUndefined();
    expect(sent.options.texts).toEqual(["a dog", "a cat", "a bird"]);
  });

  it("refuses an embed call with nothing to embed", async () => {
    withGpu(() => ({}));
    const res = await call("POST", "embed", {});
    expect(res.statusCode).toBe(400);
    expect(deduct).not.toHaveBeenCalled();
  });
});

describe("batch", () => {
  it("charges the discounted price for valid items and reports item errors", async () => {
    const res = await call("POST", "batch", {
      task: "detect",
      confidence: 0.3,
      items: [{ image_base64: PNG_B64 }, { image_base64: PNG_B64 }, { image_base64: PNG_B64, confidence: 5 }],
    });
    expect(res.statusCode).toBe(200);
    expect(res.json).toMatchObject({ task: "detect", succeeded: 2, failed: 1, credits_used: 2, credits_full_price: 2 });
    expect(res.json.results[2]).toMatchObject({ index: 2, ok: false, status: 400 });
    expect(res.json.results[0].result.objects[0].label).toBe("cat");
    expect(deduct.mock.calls[0][1]).toBe(2);
    expect(refund).not.toHaveBeenCalled();
  });

  it("refunds the share of items that fail while running", async () => {
    const res = await call("POST", "batch", {
      task: "detect",
      items: [{ image_base64: PNG_B64 }, { image_url: "http://127.0.0.1/x.png" }, { image_base64: PNG_B64 }],
    });
    expect(res.json).toMatchObject({ succeeded: 2, failed: 1, credits_used: 2 });
    expect(deduct.mock.calls[0][1]).toBe(3); // ceil(3 * 0.8)
    expect(refund.mock.calls[0][1]).toBe(1);
    const log = query.mock.calls.find(([sql]) => String(sql).includes("insert into api_usage_log"));
    expect(log?.[1]?.slice(2, 5)).toEqual(["/v1/batch", "rfdetr-nano", 2]);
  });

  it("rejects a bad envelope before charging", async () => {
    expect((await call("POST", "batch", { task: "fly", items: [{}] })).statusCode).toBe(400);
    expect((await call("POST", "batch", { task: "detect", items: [] })).statusCode).toBe(400);
    expect((await call("POST", "batch", { task: "detect", items: Array(33).fill({ image_base64: PNG_B64 }) })).statusCode).toBe(400);
    expect(deduct).not.toHaveBeenCalled();
  });
});

describe("Idempotency-Key", () => {
  it("is 501 until enabled", async () => {
    const res = await call("POST", "detect", { image_base64: PNG_B64 }, { "idempotency-key": "abc" });
    expect(res.statusCode).toBe(501);
    expect(deduct).not.toHaveBeenCalled();
  });

  it("replays a stored response without charging again, and refuses reuse for another request", async () => {
    vi.stubEnv("OPENEYE_IDEMPOTENCY_ENABLED", "true");
    const first = await call("POST", "detect", { image_base64: PNG_B64 }, { "idempotency-key": "abc" });
    const second = await call("POST", "detect", { image_base64: PNG_B64 }, { "idempotency-key": "abc" });
    expect(first.statusCode).toBe(200);
    expect(second.statusCode).toBe(200);
    expect(second.json).toEqual(first.json);
    expect(second.headers["Idempotent-Replayed"]).toBe("true");
    expect(deduct).toHaveBeenCalledOnce();

    const other = await call("POST", "detect", { image_base64: PNG_B64, confidence: 0.9 }, { "idempotency-key": "abc" });
    expect(other.statusCode).toBe(422);
  });

  it("releases the key when the call fails so a retry can run", async () => {
    vi.stubEnv("OPENEYE_IDEMPOTENCY_ENABLED", "true");
    detect.mockRejectedValueOnce(new Error("wasm crashed"));
    const failed = await call("POST", "detect", { image_base64: PNG_B64 }, { "idempotency-key": "k2" });
    expect(failed.statusCode).toBe(500);
    const retry = await call("POST", "detect", { image_base64: PNG_B64 }, { "idempotency-key": "k2" });
    expect(retry.statusCode).toBe(200);
    expect(retry.headers["Idempotent-Replayed"]).toBeUndefined();
  });

  it("answers 409 while the first request is still running", async () => {
    vi.stubEnv("OPENEYE_IDEMPOTENCY_ENABLED", "true");
    const { fingerprint } = await import("../../../api/_lib/idempotency.ts");
    const print = fingerprint({ endpoint: "/v1/detect", fields: { image_base64: PNG_B64 }, inline: null });
    idem.set("key-1|busy", { endpoint: "/v1/detect", fingerprint: print, status_code: null, response: null, age: 5 });
    const res = await call("POST", "detect", { image_base64: PNG_B64 }, { "idempotency-key": "busy" });
    expect(res.statusCode).toBe(409);
    expect(deduct).not.toHaveBeenCalled();
    // A claim older than the function's max duration belongs to a dead call and is taken over.
    idem.get("key-1|busy")!.age = 600;
    const takeover = await call("POST", "detect", { image_base64: PNG_B64 }, { "idempotency-key": "busy" });
    expect(takeover.statusCode).toBe(200);
    expect(deduct).toHaveBeenCalledOnce();
  });

  it("rejects malformed keys", async () => {
    vi.stubEnv("OPENEYE_IDEMPOTENCY_ENABLED", "true");
    const res = await call("POST", "detect", { image_base64: PNG_B64 }, { "idempotency-key": "has space" });
    expect(res.statusCode).toBe(400);
  });
});

describe("uploads", () => {
  it("is 503 until enabled", async () => {
    const res = await call("POST", "uploads", { content_type: "image/jpeg" });
    expect(res.statusCode).toBe(503);
  });

  it("issues a presigned PUT under the user's prefix and reads it back by upload_id", async () => {
    vi.stubEnv("OPENEYE_UPLOADS_ENABLED", "true");
    vi.stubEnv("BLOB_READ_WRITE_TOKEN", "vercel_blob_rw_x");
    const res = await call("POST", "uploads", { content_type: "image/png", size: 10_000_000 });
    expect(res.statusCode).toBe(200);
    expect(res.json).toMatchObject({ method: "PUT", upload_url: "https://blob.example/put?sig=1", headers: { "content-type": "image/png" } });
    expect(res.json.upload_id).toMatch(/^v1-uploads\/user-1\/[0-9a-f-]+\.png$/);
    expect(blob.presignUrl.mock.calls[0][1]).toMatchObject({ operation: "put", pathname: res.json.upload_id, ttlDays: 1 });

    const det = await call("POST", "detect", { upload_id: res.json.upload_id });
    expect(det.statusCode).toBe(200);
    expect(blob.get).toHaveBeenCalledWith(res.json.upload_id, { access: "public" });
  });

  it("refuses other users' uploads and oversized requests", async () => {
    vi.stubEnv("OPENEYE_UPLOADS_ENABLED", "true");
    vi.stubEnv("BLOB_READ_WRITE_TOKEN", "vercel_blob_rw_x");
    expect((await call("POST", "detect", { upload_id: "v1-uploads/user-2/x.png" })).statusCode).toBe(400);
    expect((await call("POST", "uploads", { content_type: "image/png", size: 30 * 1024 * 1024 })).statusCode).toBe(413);
    expect((await call("POST", "uploads", { content_type: "image/gif" })).statusCode).toBe(400);
    expect(deduct).not.toHaveBeenCalled();
  });
});

describe("usage breakdown", () => {
  it("breaks usage down per endpoint and per API key", async () => {
    usageRows.push(
      { api_key_id: "key-1", name: "prod", key_prefix: "oe_ab", endpoint: "/v1/detect", requests: 2, credits: 2, errors: 1 },
      { api_key_id: "key-1", name: "prod", key_prefix: "oe_ab", endpoint: "/v1/batch", requests: 1, credits: 4, errors: 0 },
      { api_key_id: null, name: null, key_prefix: null, endpoint: "/mcp/detect", requests: 1, credits: 1, errors: 0 },
    );
    const res = await call("GET", "usage");
    expect(res.statusCode).toBe(200);
    expect(res.json.endpoints["/v1/detect"]).toEqual({ requests: 2, credits: 2, errors: 1 });
    expect(res.json.by_endpoint).toEqual({ "/v1/detect": 2, "/v1/batch": 1, "/mcp/detect": 1 });
    expect(res.json.by_api_key[0]).toMatchObject({ api_key_id: "key-1", name: "prod", requests: 3, credits: 6, errors: 1 });
    expect(res.json.by_api_key[0].by_endpoint["/v1/batch"]).toEqual({ requests: 1, credits: 4 });
    expect(res.json.by_api_key[1]).toMatchObject({ api_key_id: null, credits: 1 });
    expect(res.json.current_api_key_id).toBe("key-1");
    expect(res.json.total_credits_used).toBe(7);
  });
});
