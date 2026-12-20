// @vitest-environment node
/**
 * Anonymous GET /api/auth/get-session must not wait for Better Auth's init
 * (1Profile discovery took a visitor's first page load to 5.3 s on 2026-12-04).
 */
import { createServer, type Server } from "node:http";
import type { AddressInfo } from "node:net";
import { afterAll, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";

const { getAuth, getSessionAuth, waitUntil, betterAuthHandler } = vi.hoisted(() => ({
  getAuth: vi.fn(),
  getSessionAuth: vi.fn(),
  waitUntil: vi.fn(),
  betterAuthHandler: vi.fn(),
}));
vi.mock("../../../api/_lib/auth.js", () => ({ getAuth, getSessionAuth }));
vi.mock("@vercel/functions", () => ({ waitUntil }));
vi.mock("better-auth/node", async (original) => ({
  ...(await original<typeof import("better-auth/node")>()),
  toNodeHandler: () => betterAuthHandler,
}));

// Fresh module per test: api/auth.ts caches the (possibly pending) init.
let handler: typeof import("../../../api/auth").default;

let server: Server;
let base: string;

beforeAll(async () => {
  server = createServer((req, res) => void handler(req, res));
  await new Promise<void>((resolve) => server.listen(0, "127.0.0.1", resolve));
  base = `http://127.0.0.1:${(server.address() as AddressInfo).port}`;
});
afterAll(() => new Promise((resolve) => server.close(resolve)));

beforeEach(async () => {
  vi.clearAllMocks();
  vi.resetModules();
  handler = (await import("../../../api/auth")).default;
  getAuth.mockResolvedValue({});
  getSessionAuth.mockResolvedValue({});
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

  it.each([
    "better-auth.session_token=abc.def",
    "__Secure-better-auth.session_token=abc.def",
    "better-auth-session_token=abc.def",
    "theme=dark; __Secure-better-auth.session_token=abc.def; x=1",
  ])("leaves requests with %s to Better Auth", async (cookie) => {
    const res = await fetch(base + SESSION, { headers: { cookie } });
    expect(await res.json()).toBe("better-auth");
  });

  // api/auth.ts matches the cookie itself so it doesn't load Better Auth; it must
  // agree with Better Auth's own getSessionCookie().
  it.each([
    "theme=dark",
    "better-auth.session_token=",
    "xbetter-auth.session_token=abc",
    "better-auth.session_data=abc",
    "better-auth.session_token=abc",
    "__Secure-better-auth.session_token=abc; theme=dark",
  ])("agrees with getSessionCookie() on %s", async (cookie) => {
    const { getSessionCookie } = await import("better-auth/cookies");
    const res = await fetch(base + SESSION, { headers: { cookie } });
    expect((await res.json()) === "better-auth").toBe(Boolean(getSessionCookie(new Headers({ cookie }))));
  });

  it("retries init after a failure instead of caching it", async () => {
    const log = vi.spyOn(console, "error").mockImplementation(() => {});
    getAuth.mockRejectedValueOnce(new Error("discovery down"));
    await fetch(base + SESSION);
    await waitUntil.mock.calls[0][0];
    const res = await fetch(`${base}/api/auth?__path=list-accounts`);
    expect(await res.json()).toBe("better-auth");
    expect(getAuth).toHaveBeenCalledTimes(2);
    log.mockRestore();
  });

  it("reads a signed-in session without waiting for the 1Profile instance", async () => {
    getAuth.mockReturnValue(new Promise(() => {})); // discovery still pending
    const res = await fetch(base + SESSION, { headers: { cookie: "better-auth.session_token=abc.def" } });
    expect(await res.json()).toBe("better-auth");
    expect(getSessionAuth).toHaveBeenCalledTimes(1);
    expect(getAuth).not.toHaveBeenCalled();
  });

  it("leaves other auth routes to Better Auth", async () => {
    expect(await (await fetch(`${base}/api/auth?__path=list-accounts`)).json()).toBe("better-auth");
    expect(await (await fetch(base + SESSION, { method: "POST" })).json()).toBe("better-auth");
  });
});
