/**
 * api/v1.ts must route before it authenticates (agents discover the API by
 * fetching /v1 without a key), and log failed inference calls so they count
 * toward the key's rate limit. It must not load Better Auth either: its init
 * fires a 1Profile discovery fetch and schema check on every cold start.
 */
import { describe, it, expect, vi, beforeEach } from "vitest";
import { Readable } from "node:stream";

const query = vi.fn(async (_sql: string, _params?: unknown[]): Promise<{ rows: Record<string, unknown>[] }> => ({
  rows: [{ n: 0 }],
}));
vi.mock("../../../api/_lib/db.js", () => ({ pool: { query } }));
vi.mock("../../../api/_lib/auth.js", () => {
  throw new Error("api/v1.ts must not import Better Auth");
});
vi.mock("../../../api/_lib/detector.js", () => ({
  decodeImage: vi.fn(() => ({ width: 2, height: 2 })),
  detect: vi.fn(async () => ({ objects: [{ label: "cat", confidence: 0.9 }], inferenceMs: 5 })),
}));
const deduct = vi.fn(async () => true);
vi.mock("../../../api/_lib/credits.js", () => ({
  CREDIT_COSTS: { detect: 1, depth: 2, describe: 3 },
  deduct,
  refund: vi.fn(),
  getBalances: vi.fn(async () => ({ app: 10, electrum: null })),
}));

const { default: handler } = await import("../../../api/v1.ts");

function call(method: string, url: string, headers: Record<string, string> = {}, body?: Buffer) {
  const req = Readable.from(body ? [body] : []) as unknown as import("node:http").IncomingMessage;
  Object.assign(req, { method, url, headers });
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
  return handler(req, res as unknown as import("node:http").ServerResponse).then(() => res);
}

describe("hosted /v1 routing", () => {
  beforeEach(() => query.mockClear());

  it("serves a public index without a key", async () => {
    const res = await call("GET", "/api/v1?__path=");
    expect(res.statusCode).toBe(200);
    const paths = JSON.parse(res.body).endpoints.map((e: { path: string }) => e.path);
    expect(paths).toContain("/v1/detect");
    expect(query).not.toHaveBeenCalled();
  });

  it("serves the model catalog without a key", async () => {
    const res = await call("GET", "/api/v1?__path=models");
    expect(res.statusCode).toBe(200);
    expect(JSON.parse(res.body).map((m: { id: string }) => m.id)).toContain("rfdetr-nano");
  });

  it("serves an OpenAPI document covering every route, without a key", async () => {
    const res = await call("GET", "/api/v1?__path=openapi.json");
    expect(res.statusCode).toBe(200);
    expect(res.headers["Access-Control-Allow-Origin"]).toBe("*");
    const spec = JSON.parse(res.body);
    expect(spec.openapi).toBe("3.1.0");
    const index = JSON.parse((await call("GET", "/api/v1?__path=")).body);
    const routes = index.endpoints.map((e: { path: string }) => e.path);
    // describe is hidden while OPENROUTER_API_KEY is unset, like the MCP tools/list.
    const expected = routes.filter((p: string) => process.env.OPENROUTER_API_KEY || p !== "/v1/describe");
    expect(Object.keys(spec.paths).sort()).toEqual(expected.sort());
    expect(Object.keys(spec.paths["/v1/detect"].post.requestBody.content)).toEqual(
      expect.arrayContaining(["multipart/form-data", "application/json", "image/png"]),
    );
    expect(query).not.toHaveBeenCalled();
  });

  it("returns 404 / 405 before asking for a key", async () => {
    expect((await call("GET", "/api/v1?__path=nope")).statusCode).toBe(404);
    const wrong = await call("GET", "/api/v1?__path=detect");
    expect(wrong.statusCode).toBe(405);
    expect(wrong.headers.Allow).toBe("POST");
    expect(query).not.toHaveBeenCalled();
  });

  it("still requires a key for inference and usage", async () => {
    expect((await call("POST", "/api/v1?__path=detect")).statusCode).toBe(401);
    expect((await call("GET", "/api/v1?__path=usage")).statusCode).toBe(401);
  });

  it("logs a failed inference call with its status", async () => {
    query.mockImplementation(async (sql: string) =>
      String(sql).includes("update api_keys")
        ? { rows: [{ id: "key-1", user_id: "user-1", rate_limit: 60, scopes: ["inference"], email: null }] }
        : { rows: [{ n: 0 }] },
    );
    const res = await call("POST", "/api/v1?__path=detect", {
      authorization: "Bearer oe_test",
      "content-type": "multipart/form-data; boundary=x",
      "user-agent": "openeye-mcp/0.3.0",
    });
    expect(res.statusCode).toBe(400);
    const insert = query.mock.calls.find(([sql]) => String(sql).includes("insert into api_usage_log"));
    expect(insert?.[1]).toEqual(["key-1", "user-1", "/v1/detect", "rfdetr-nano", 0, null, 400, "openeye-mcp/0.3.0"]);
  });

  describe("image input formats", () => {
    const PNG = Buffer.from([0x89, 0x50, 0x4e, 0x47, 0, 0, 0, 0, 0]);
    const keyed = (type: string) => ({ authorization: "Bearer oe_test", "content-type": type });
    beforeEach(() => {
      deduct.mockClear();
      query.mockImplementation(async (sql: string) =>
        String(sql).includes("update api_keys")
          ? { rows: [{ id: "key-1", user_id: "user-1", rate_limit: 60, scopes: ["inference"], email: null }] }
          : { rows: [{ n: 0 }] },
      );
    });

    it("accepts JSON with image_base64 and a confidence", async () => {
      const body = Buffer.from(JSON.stringify({ image_base64: PNG.toString("base64"), confidence: 0.5 }));
      const res = await call("POST", "/api/v1?__path=detect", keyed("application/json"), body);
      expect(res.statusCode).toBe(200);
      expect(JSON.parse(res.body).objects[0].label).toBe("cat");
      expect(deduct).toHaveBeenCalledOnce();
    });

    it("accepts a raw image/png body", async () => {
      const res = await call("POST", "/api/v1?__path=detect", keyed("image/png"), PNG);
      expect(res.statusCode).toBe(200);
    });

    it("rejects private image_url values in JSON without charging", async () => {
      const body = Buffer.from(JSON.stringify({ image_url: "http://127.0.0.1/cat.png" }));
      const res = await call("POST", "/api/v1?__path=detect", keyed("application/json"), body);
      expect(res.statusCode).toBe(400);
      expect(deduct).not.toHaveBeenCalled();
    });

    it("explains every accepted format on an unsupported content type", async () => {
      const res = await call("POST", "/api/v1?__path=detect", keyed("text/plain"), Buffer.from("hi"));
      expect(res.statusCode).toBe(415);
      expect(JSON.parse(res.body).error).toMatch(/image_url/);
    });
  });
});
