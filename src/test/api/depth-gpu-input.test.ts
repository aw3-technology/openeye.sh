// @vitest-environment node
/**
 * Pieces behind the new hosted endpoints that don't need a model: the depth
 * map encoding and statistics, the GPU host client's error mapping, the
 * image_url content-type / size checks, and model file resolution.
 */
import { describe, it, expect, vi, afterEach } from "vitest";
import { PNG } from "pngjs";

const lookup = vi.fn(async () => [{ address: "93.184.216.34", family: 4 }]);
vi.mock("node:dns/promises", () => ({ lookup, default: { lookup } }));

const { depthStats, encodeDepthPng, mapSize, preprocessDepth } = await import("../../../api/_lib/depth.ts");
const { gpuInfer } = await import("../../../api/_lib/gpu.ts");
const { loadImage } = await import("../../../api/_lib/image-input.ts");
const { modelFileAvailable, resolveModelFile } = await import("../../../api/_lib/model-files.ts");

afterEach(() => {
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
});

describe("depth encoding", () => {
  it("computes statistics over the raw output", () => {
    const stats = depthStats(Float32Array.from({ length: 101 }, (_, i) => i));
    expect(stats).toEqual({ min: 0, max: 100, mean: 50, median: 50, p5: 5, p95: 95 });
  });

  it("caps the map's longest side at 1024 px and keeps the aspect ratio", () => {
    expect(mapSize(4000, 3000)).toEqual({ width: 1024, height: 768 });
    expect(mapSize(640, 480)).toEqual({ width: 640, height: 480 });
  });

  it("writes an 8-bit grayscale PNG where the largest value is white", () => {
    const depth = Float32Array.from([0, 1, 2, 3]); // 2x2
    const png = encodeDepthPng(depth, 2, 2, { width: 2, height: 2 }, depthStats(depth));
    const decoded = PNG.sync.read(png);
    expect([decoded.width, decoded.height]).toEqual([2, 2]);
    const gray = [0, 1, 2, 3].map((i) => decoded.data[i * 4]);
    expect(gray[0]).toBe(0);
    expect(gray[3]).toBe(255);
    expect(gray[1]).toBeLessThan(gray[2]);
  });

  it("normalizes a 518x518 ImageNet tensor", () => {
    const white = { width: 2, height: 2, data: new Uint8Array(16).fill(255) };
    const t = preprocessDepth(white);
    expect(t.length).toBe(3 * 518 * 518);
    expect(t[0]).toBeCloseTo((1 - 0.485) / 0.229, 4);
  });
});

describe("GPU host client", () => {
  const respond = (status: number, body: unknown) => vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify(body), { status })));

  it("is 503 until configured", async () => {
    await expect(gpuInfer("ocr", Buffer.from("x"), {})).rejects.toMatchObject({ status: 503 });
  });

  it("passes validation and availability errors through and hides host failures", async () => {
    vi.stubEnv("OPENEYE_GPU_URL", "https://gpu.example.com");
    vi.stubEnv("OPENEYE_GPU_TOKEN", "t");
    respond(400, { detail: "boxes must be normalized" });
    await expect(gpuInfer("segment", null, {})).rejects.toMatchObject({ status: 400, message: "boxes must be normalized" });
    respond(503, { error: "SAM 2 weights missing", detail: "SAM 2 weights missing" });
    await expect(gpuInfer("segment", null, {})).rejects.toMatchObject({ status: 503 });
    respond(500, { detail: "Traceback ..." });
    await expect(gpuInfer("segment", null, {})).rejects.toMatchObject({ status: 502 });
    vi.stubGlobal("fetch", vi.fn(async () => Promise.reject(new Error("ECONNREFUSED"))));
    await expect(gpuInfer("segment", null, {})).rejects.toMatchObject({ status: 502 });
  });
});

describe("image_url checks", () => {
  const fetchWith = (res: Response) => vi.fn(async () => res) as unknown as typeof fetch;

  it("refuses non-image content types", async () => {
    const html = new Response("<html>", { status: 200, headers: { "content-type": "text/html; charset=utf-8" } });
    await expect(loadImage({ image_url: "https://example.com/page" }, fetchWith(html))).rejects.toMatchObject({ status: 415 });
  });

  it("accepts images up to 20 MB and refuses bigger ones", async () => {
    const ok = new Response(new Uint8Array(5 * 1024 * 1024), { status: 200, headers: { "content-type": "image/jpeg" } });
    expect((await loadImage({ image_url: "https://example.com/big.jpg" }, fetchWith(ok))).length).toBe(5 * 1024 * 1024);
    const big = new Response("x", { status: 200, headers: { "content-type": "image/jpeg", "content-length": String(21 * 1024 * 1024) } });
    await expect(loadImage({ image_url: "https://example.com/huge.jpg" }, fetchWith(big))).rejects.toMatchObject({ status: 413 });
  });

  it("accepts octet-stream from object stores", async () => {
    const s3 = new Response(new Uint8Array([1, 2]), { status: 200, headers: { "content-type": "binary/octet-stream" } });
    expect((await loadImage({ image_url: "https://bucket.example.com/x" }, fetchWith(s3))).length).toBe(2);
  });

  it("keeps base64 images under the 4 MB request cap", async () => {
    const b64 = Buffer.alloc(4 * 1024 * 1024 + 1).toString("base64");
    await expect(loadImage({ image_base64: b64 })).rejects.toMatchObject({ status: 413 });
  });
});

describe("model files", () => {
  it("finds the bundled RF-DETR Nano and nothing else without a base URL", async () => {
    vi.stubEnv("OPENEYE_MODEL_BASE_URL", "");
    expect(modelFileAvailable("rfdetr-nano.onnx")).toBe(true);
    expect(modelFileAvailable("rfdetr-small.onnx")).toBe(false);
    await expect(resolveModelFile("rfdetr-small.onnx")).rejects.toThrow(/OPENEYE_MODEL_BASE_URL/);
  });

  it("only trusts an https base URL", () => {
    vi.stubEnv("OPENEYE_MODEL_BASE_URL", "http://models.example.com");
    expect(modelFileAvailable("rfdetr-small.onnx")).toBe(false);
    vi.stubEnv("OPENEYE_MODEL_BASE_URL", "https://models.example.com/");
    expect(modelFileAvailable("rfdetr-small.onnx")).toBe(true);
  });
});
