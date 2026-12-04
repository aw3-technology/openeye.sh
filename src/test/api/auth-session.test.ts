// @vitest-environment node
/**
 * Anonymous GET /api/auth/get-session must not wait for Better Auth's init
 * (1Profile discovery took a visitor's first page load to 5.3 s on 2026-12-04).
 */
import { createServer, type Server } from "node:http";
import type { AddressInfo } from "node:net";
import { afterAll, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";

const { getAuth, waitUntil, betterAuthHandler } = vi.hoisted(() => ({
  getAuth: vi.fn(),
  waitUntil: vi.fn(),
  betterAuthHandler: vi.fn(),
}));
vi.mock("../../../api/_lib/auth.js", () => ({ getAuth }));
vi.mock("@vercel/functions", () => ({ waitUntil }));
vi.mock("better-auth/node", async (original) => ({
  ...(await original<typeof import("better-auth/node")>()),
  toNodeHandler: () => betterAuthHandler,
}));

import handler from "../../../api/auth";

let server: Server;
let base: string;

beforeAll(async () => {
  server = createServer((req, res) => void handler(req, res));
  await new Promise<void>((resolve) => server.listen(0, "127.0.0.1", resolve));
  base = `http://127.0.0.1:${(server.address() as AddressInfo).port}`;
});
afterAll(() => new Promise((resolve) => server.close(resolve)));

beforeEach(() => {
  vi.clearAllMocks();
  getAuth.mockResolvedValue({});
  betterAuthHandler.mockImplementation((_req, res) => res.end('"better-auth"'));
});

// vercel.json rewrites /api/auth/<rest> to this form.
const SESSION = "/api/auth?__path=get-session";

describe("GET /api/auth/get-session", () => {
  it("answers null without a session cookie while init is still pending", async () => {
    getAuth.mockReturnValue(new Promise(() => {}));
    const res = await fetch(base + SESSION, { headers: { cookie: "theme=dark" } });
    expect(res.status).toBe(200);
    expect(res.headers.get("cache-control")).toBe("no-store");
    expect(await res.json()).toBeNull();
    expect(waitUntil).toHaveBeenCalledTimes(1); // init goes on in the background
    expect(betterAuthHandler).not.toHaveBeenCalled();
  });

  it("survives a failed background init", async () => {
    const log = vi.spyOn(console, "error").mockImplementation(() => {});
    getAuth.mockRejectedValue(new Error("boom"));
    expect((await fetch(base + SESSION)).status).toBe(200);
    await expect(waitUntil.mock.calls[0][0]).resolves.toBeUndefined();
    expect(log).toHaveBeenCalled();
    log.mockRestore();
  });

  it.each(["better-auth.session_token", "__Secure-better-auth.session_token"])("leaves requests with %s to Better Auth", async (name) => {
    const res = await fetch(base + SESSION, { headers: { cookie: `${name}=abc.def` } });
    expect(await res.json()).toBe("better-auth");
  });

  it("leaves other auth routes to Better Auth", async () => {
    expect(await (await fetch(`${base}/api/auth?__path=list-accounts`)).json()).toBe("better-auth");
    expect(await (await fetch(base + SESSION, { method: "POST" })).json()).toBe("better-auth");
  });
});
