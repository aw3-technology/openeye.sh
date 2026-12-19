import { describe, expect, it } from "vitest";
import {
  AuthenticationError,
  BadRequestError,
  ConflictError,
  ConnectionError,
  InsufficientCreditsError,
  NotAvailableError,
  OpenEye,
  OpenEyeError,
  RateLimitError,
  ServerError,
  type FetchLike,
} from "../src/index.js";

const PNG = new Uint8Array([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a, 0, 0, 0, 0]);
const DETECT = {
  model: "rfdetr-nano",
  objects: [{ label: "cat", confidence: 0.9, bbox: { x: 0.1, y: 0.2, w: 0.3, h: 0.4 } }],
  image: { width: 640, height: 480 },
  inference_ms: 12,
  credits_used: 1,
};

interface Sent {
  url: string;
  init: RequestInit;
  headers: Record<string, string>;
}

type Reply = Response | Error | ((s: Sent) => Response);

const json = (status: number, body: unknown, headers: Record<string, string> = {}) =>
  new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json", ...headers } });

function fake(...replies: Reply[]) {
  const sent: Sent[] = [];
  const fetch: FetchLike = async (url, init) => {
    const s = { url, init, headers: (init.headers ?? {}) as Record<string, string> };
    sent.push(s);
    const r = replies.length > 1 ? replies.shift()! : replies[0];
    if (r instanceof Error) throw r;
    if (typeof r === "function") return r(s);
    return r.clone();
  };
  const slept: number[] = [];
  const client = new OpenEye({ apiKey: "oe_test", fetch, sleep: async (ms) => void slept.push(ms) });
  return { client, sent, slept };
}

const body = (s: Sent) => JSON.parse(s.init.body as string);

describe("request shapes", () => {
  it("detect with bytes sends multipart with options and auth", async () => {
    const { client, sent } = fake(json(200, DETECT));
    const res = await client.detect({ image: PNG, confidence: 0.5, model: "rfdetr-small" });
    expect(res.objects[0].label).toBe("cat");
    const s = sent[0];
    expect(s.url).toBe("https://openeye.sh/v1/detect");
    expect(s.init.method).toBe("POST");
    expect(s.headers.authorization).toBe("Bearer oe_test");
    expect(s.headers["user-agent"]).toMatch(/^openeye-client-typescript\//);
    expect(s.headers["idempotency-key"]).toBeUndefined();
    const form = s.init.body as FormData;
    expect(form).toBeInstanceOf(FormData);
    const file = form.get("file") as File;
    expect(file.type).toBe("image/png");
    expect(new Uint8Array(await file.arrayBuffer())).toEqual(PNG);
    expect(form.get("confidence")).toBe("0.5");
    expect(form.get("model")).toBe("rfdetr-small");
    expect(form.has("prompt")).toBe(false);
  });

  it("detect with imageUrl + prompt sends snake_case JSON", async () => {
    const { client, sent } = fake(json(200, { ...DETECT, model: "owlv2", classes: ["red car"] }));
    const res = await client.detect({ imageUrl: "https://e.com/a.jpg", prompt: "red car", idempotencyKey: "k" });
    expect(body(sent[0])).toEqual({ image_url: "https://e.com/a.jpg", prompt: "red car" });
    expect(sent[0].headers["content-type"]).toBe("application/json");
    expect(sent[0].headers["idempotency-key"]).toBe("k");
    expect(res.classes).toEqual(["red car"]);
  });

  it("validates image sources", async () => {
    const { client } = fake(json(200, DETECT));
    await expect(client.detect({})).rejects.toThrow(TypeError);
    await expect(client.detect({ image: PNG, imageUrl: "https://x" })).rejects.toThrow(/only one/);
    await expect(client.embed({})).rejects.toThrow(TypeError);
  });

  it("depth / describe / ocr / segment / embed hit their paths with their options", async () => {
    const { client, sent } = fake(json(200, {}));
    await client.depth({ uploadId: "v1-uploads/u/a.png" });
    await client.describe({ imageUrl: "https://e/a.png", prompt: "what?" });
    await client.ocr({ imageUrl: "https://e/a.png" });
    await client.segment({ image: PNG, boxes: [{ x: 0, y: 0, w: 1, h: 1 }], points: [{ x: 0.5, y: 0.5, label: 1 }] });
    await client.embed({ texts: ["a cat"] });
    await client.embed({ image: PNG, texts: ["a cat"] });
    expect(sent.map((s) => new URL(s.url).pathname)).toEqual([
      "/v1/depth",
      "/v1/describe",
      "/v1/ocr",
      "/v1/segment",
      "/v1/embed",
      "/v1/embed",
    ]);
    expect(body(sent[0])).toEqual({ upload_id: "v1-uploads/u/a.png" });
    expect(body(sent[1])).toEqual({ image_url: "https://e/a.png", prompt: "what?" });
    const seg = sent[3].init.body as FormData;
    expect(JSON.parse(seg.get("boxes") as string)).toEqual([{ x: 0, y: 0, w: 1, h: 1 }]);
    expect(JSON.parse(seg.get("points") as string)).toEqual([{ x: 0.5, y: 0.5, label: 1 }]);
    expect(body(sent[4])).toEqual({ texts: ["a cat"] });
    expect(JSON.parse((sent[5].init.body as FormData).get("texts") as string)).toEqual(["a cat"]);
  });

  it("batch normalizes items and passes shared options", async () => {
    const reply = {
      task: "detect",
      results: [
        { index: 0, ok: true, status: 200, result: DETECT },
        { index: 1, ok: false, status: 400, error: "bad" },
      ],
      succeeded: 1,
      failed: 1,
      credits_used: 1,
      credits_full_price: 2,
    };
    const { client, sent } = fake(json(200, reply));
    const res = await client.batch("detect", ["https://e/a.jpg", PNG, { upload_id: "x", confidence: 0.7 }], {
      options: { confidence: 0.3, model: undefined },
      idempotencyKey: "b1",
    });
    const b = body(sent[0]);
    expect(b.task).toBe("detect");
    expect(b.confidence).toBe(0.3);
    expect("model" in b).toBe(false);
    expect(b.items[0]).toEqual({ image_url: "https://e/a.jpg" });
    expect(Uint8Array.from(atob(b.items[1].image_base64), (c) => c.charCodeAt(0))).toEqual(PNG);
    expect(b.items[2]).toEqual({ upload_id: "x", confidence: 0.7 });
    const first = res.results[0];
    expect(first.ok && first.result.objects[0].label).toBe("cat");
    const second = res.results[1];
    expect(!second.ok && second.error).toBe("bad");
  });

  it("models and usage are GETs; usage passes days", async () => {
    const { client, sent } = fake(json(200, [{ id: "rfdetr-nano", default: true }]), json(200, { by_api_key: [], endpoints: {} }));
    expect((await client.models())[0].id).toBe("rfdetr-nano");
    await client.usage(7);
    expect(sent[0].init.method).toBe("GET");
    expect(sent[1].url).toBe("https://openeye.sh/v1/usage?days=7");
  });

  it("honors baseUrl and works without a key", async () => {
    const sent: string[] = [];
    const client = new OpenEye({
      apiKey: "",
      baseUrl: "http://localhost:8000/",
      fetch: async (url, init) => {
        sent.push(url);
        expect((init.headers as Record<string, string>).authorization).toBeUndefined();
        return json(200, []);
      },
    });
    await client.models();
    expect(sent[0]).toBe("http://localhost:8000/v1/models");
  });
});

describe("errors", () => {
  const cases: [number, typeof OpenEyeError][] = [
    [400, BadRequestError],
    [401, AuthenticationError],
    [402, InsufficientCreditsError],
    [409, ConflictError],
    [413, BadRequestError],
    [422, BadRequestError],
    [429, RateLimitError],
    [500, ServerError],
    [501, NotAvailableError],
    [503, NotAvailableError],
  ];
  it.each(cases)("maps %i", async (status, Cls) => {
    const { client, sent } = fake(json(status, { error: "nope" }, { "retry-after": "7" }));
    const err = await client.detect({ image: PNG }).catch((e) => e);
    expect(err).toBeInstanceOf(Cls);
    expect(err).toBeInstanceOf(OpenEyeError);
    expect(err.status).toBe(status);
    expect(err.message).toBe("nope");
    if (err instanceof RateLimitError) expect(err.retryAfter).toBe(7);
    expect(sent).toHaveLength(1); // unkeyed POSTs never retry
  });

  it("reads FastAPI's detail field", async () => {
    const { client } = fake(json(402, { detail: "Insufficient credits" }));
    await expect(client.detect({ image: PNG })).rejects.toThrow("Insufficient credits");
  });
});

describe("retries", () => {
  it("retries GETs on 503 honoring Retry-After", async () => {
    const { client, sent, slept } = fake(json(503, { error: "busy" }, { "retry-after": "2" }), json(200, []));
    expect(await client.models()).toEqual([]);
    expect(sent).toHaveLength(2);
    expect(slept).toEqual([2000]);
  });

  it("retries keyed POSTs with the same key", async () => {
    const { client, sent } = fake(json(429, { error: "slow" }), json(502, { error: "gw" }), json(200, DETECT));
    await client.detect({ image: PNG, idempotencyKey: "abc" });
    expect(sent).toHaveLength(3);
    expect(new Set(sent.map((s) => s.headers["idempotency-key"]))).toEqual(new Set(["abc"]));
  });

  it("gives up after maxRetries", async () => {
    const sent: string[] = [];
    const client = new OpenEye({
      apiKey: "oe_x",
      maxRetries: 1,
      sleep: async () => {},
      fetch: async (url) => {
        sent.push(url);
        return json(504, { error: "timeout" });
      },
    });
    await expect(client.models()).rejects.toBeInstanceOf(ServerError);
    expect(sent).toHaveLength(2);
  });

  it("retries network errors only when safe", async () => {
    const a = fake(new TypeError("fetch failed"));
    await expect(a.client.detect({ image: PNG })).rejects.toBeInstanceOf(ConnectionError);
    expect(a.sent).toHaveLength(1);
    const b = fake(new TypeError("fetch failed"), json(200, []));
    expect(await b.client.models()).toEqual([]);
    expect(b.sent).toHaveLength(2);
  });
});

describe("uploads", () => {
  const BIG = new Uint8Array(4 * 1024 * 1024 + 10);
  BIG.set(PNG);
  const flow = (s: Sent) => {
    if (s.url.endsWith("/v1/uploads")) {
      return json(200, {
        upload_id: "v1-uploads/u/1.png",
        upload_url: "https://blob.example/put?sig=1",
        method: "PUT",
        headers: { "content-type": "image/png" },
        max_bytes: 20971520,
        expires_at: "2026-12-20T00:00:00Z",
      });
    }
    if (s.url.startsWith("https://blob.example")) return json(200, {});
    return json(200, DETECT);
  };

  it("auto-uploads images of 4 MB or more", async () => {
    const { client, sent } = fake(flow);
    await client.detect({ image: BIG, confidence: 0.4 });
    const [up, put, det] = sent;
    expect(body(up)).toEqual({ content_type: "image/png", size: BIG.byteLength });
    expect(put.init.method).toBe("PUT");
    expect(put.headers.authorization).toBeUndefined();
    expect(put.headers["content-type"]).toBe("image/png");
    expect((put.init.body as Uint8Array).byteLength).toBe(BIG.byteLength);
    expect(body(det)).toEqual({ confidence: 0.4, upload_id: "v1-uploads/u/1.png" });
  });

  it("upload() returns the id; oversized images are refused locally", async () => {
    const { client } = fake(flow);
    expect(await client.upload(new Blob([PNG], { type: "image/png" }))).toBe("v1-uploads/u/1.png");
    await expect(client.detect({ image: new Uint8Array(21 * 1024 * 1024) })).rejects.toThrow(RangeError);
  });

  it("a failed PUT raises", async () => {
    const { client } = fake((s) =>
      s.url.endsWith("/v1/uploads")
        ? json(200, { upload_id: "x", upload_url: "https://blob.example/p", method: "PUT", headers: {} })
        : new Response("expired", { status: 403 }),
    );
    await expect(client.upload(PNG)).rejects.toThrow(/Upload failed: expired/);
  });
});
