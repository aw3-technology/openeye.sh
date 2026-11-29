// @vitest-environment node
/**
 * /api/data writes fleet rows the control plane reads back as enums
 * (backend/src/fleet/models/enums.py). A prober stored a device with
 * status "bogus" on 2026-11-27; enum columns must reject unknown values.
 */
import { describe, it, expect, vi, beforeEach } from "vitest";
import { Readable } from "node:stream";

const query = vi.fn(async (_sql: string, _params?: unknown[]) => ({ rows: [{ id: "00000000-0000-4000-8000-000000000001" }], rowCount: 1 }));
vi.mock("../../../api/_lib/db.js", () => ({ pool: { query, connect: vi.fn() } }));
vi.mock("../../../api/_lib/session.js", () => ({ requireUser: vi.fn(async () => ({ id: "user-1" })) }));
vi.mock("@vercel/blob", () => ({ put: vi.fn() }));

const { default: handler } = await import("../../../api/data.ts");

function post(resource: string, body: unknown) {
  const req = Readable.from([Buffer.from(JSON.stringify(body))]) as unknown as import("node:http").IncomingMessage;
  Object.assign(req, { method: "POST", url: `/api/data?__path=${resource}`, headers: { "content-type": "application/json" } });
  const res = {
    statusCode: 200,
    body: "",
    setHeader() {},
    end(chunk?: string) {
      this.body = chunk ?? "";
    },
  };
  return handler(req, res as unknown as import("node:http").ServerResponse).then(() => res);
}

describe("/api/data enum columns", () => {
  beforeEach(() => query.mockClear());

  it("rejects an unknown device status without touching the database", async () => {
    const res = await post("devices", { name: "x", device_type: "edge_node", status: "bogus" });
    expect(res.statusCode).toBe(400);
    expect(JSON.parse(res.body).error).toMatch(/status must be one of: pending, online/);
    expect(query).not.toHaveBeenCalled();
  });

  it("rejects an unknown deployment strategy", async () => {
    const res = await post("deployments", { name: "d", model_id: "yolov8", strategy: "yolo" });
    expect(res.statusCode).toBe(400);
  });

  it("accepts known values", async () => {
    const res = await post("devices", { name: "x", device_type: "camera", status: "pending" });
    expect(res.statusCode, res.body).not.toBe(400);
  });
});
