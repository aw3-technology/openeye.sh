// @vitest-environment node
/**
 * api/cred.ts must only expose read/purchase routes and always use the
 * session's identity — never let the browser issue credits or read someone
 * else's balance.
 */
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { Readable } from "node:stream";

vi.mock("../../../api/_lib/session.js", () => ({
  requireUser: vi.fn(async () => ({ id: "user-1", email: "me@example.com", name: "Me" })),
}));

const { default: handler } = await import("../../../api/cred.ts");
const { requireUser } = await import("../../../api/_lib/session.js");

function call(method: string, url: string, body?: unknown) {
  const req = Readable.from(body ? [Buffer.from(JSON.stringify(body))] : []) as unknown as import("node:http").IncomingMessage;
  Object.assign(req, { method, url, headers: { "content-type": "application/json" } });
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

describe("cred proxy", () => {
  const fetchMock = vi.fn(async (_url: string, _init?: RequestInit) => new Response(JSON.stringify({ ok: true }), { status: 200 }));

  beforeEach(() => {
    process.env.CRED_API_KEY = "server-key";
    fetchMock.mockClear();
    vi.stubGlobal("fetch", fetchMock);
  });

  it("refuses to issue credits", async () => {
    const res = await call("POST", "/api/cred/issue", { amount: 1_000_000 });
    expect(res.statusCode).toBe(404);
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("refuses browser-side deductions", async () => {
    const res = await call("POST", "/api/cred/deduct", { amount: 1 });
    expect(res.statusCode).toBe(404);
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("refuses unknown and wrong-method routes", async () => {
    expect((await call("GET", "/api/cred/admin/users")).statusCode).toBe(404);
    expect((await call("POST", "/api/cred/balance")).statusCode).toBe(405);
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("uses the session email for balance, ignoring a spoofed one", async () => {
    await call("GET", "/api/cred/balance?email=victim@example.com&user_id=victim");
    const url = new URL(String(fetchMock.mock.calls[0][0]));
    expect(url.pathname.endsWith("/credits-api/balance")).toBe(true);
    expect(url.searchParams.get("email")).toBe("me@example.com");
    expect(url.searchParams.has("user_id")).toBe(false);
  });

  it("scopes transactions to the signed-in user", async () => {
    await call("GET", "/api/cred/transactions?offset=0&limit=20");
    const url = new URL(String(fetchMock.mock.calls[0][0]));
    expect(url.searchParams.get("email")).toBe("me@example.com");
    expect(url.searchParams.get("limit")).toBe("20");
  });

  it("lists only OpenEye's transactions, as { data, has_more }", async () => {
    vi.stubEnv("CRED_CREDIT_TYPE_ID", "oe-type");
    const rows = [
      { id: "1", credit_type_id: "oe-type", amount: -1, reason: "OpenEye API /v1/detect" },
      { id: "2", credit_type_id: "scrappy-type", amount: -5, reason: "Cloud browser session" },
    ];
    fetchMock.mockResolvedValueOnce(new Response(JSON.stringify({ transactions: rows, limit: 2, offset: 0 }), { status: 200 }));
    const res = await call("GET", "/api/cred/transactions?offset=0&limit=2&credit_type_id=other");
    vi.unstubAllEnvs();
    expect(new URL(String(fetchMock.mock.calls[0][0])).searchParams.get("credit_type_id")).toBe("oe-type");
    expect(JSON.parse(res.body)).toEqual({ data: [rows[0]], has_more: true });
  });

  it("logs a failed Cred call, since the browser only sees the status", async () => {
    const log = vi.spyOn(console, "error").mockImplementation(() => {});
    fetchMock.mockResolvedValueOnce(new Response(JSON.stringify({ error: "db timeout" }), { status: 500 }));
    const res = await call("GET", "/api/cred/transactions");
    expect(res.statusCode).toBe(500);
    expect(log).toHaveBeenCalledWith("[api/cred] upstream 500: GET transactions", expect.stringContaining("db timeout"));
    log.mockRestore();
  });

  it("forces identity into user sync", async () => {
    await call("POST", "/api/cred/users", { external_id: "someone-else", user_id: "someone-else" });
    const body = JSON.parse(String((fetchMock.mock.calls[0][1] as RequestInit).body));
    expect(body.external_id).toBe("user-1");
    expect(body.user_id).toBe("user-1");
    expect(body.email).toBe("me@example.com");
  });

  describe("with Electrum on (ELECTRUM_ENABLED) and a verified email", () => {
    beforeEach(() => {
      process.env.ELECTRUM_ENABLED = "true";
      vi.mocked(requireUser).mockResolvedValue({ id: "user-1", email: "Me@Example.com", name: "Me", emailVerified: true } as never);
      fetchMock.mockImplementation(async () => new Response(JSON.stringify({ ok: true }), { status: 200 }));
    });
    afterEach(() => {
      delete process.env.ELECTRUM_ENABLED;
      fetchMock.mockImplementation(async () => new Response(JSON.stringify({ ok: true }), { status: 200 }));
      vi.mocked(requireUser).mockResolvedValue({ id: "user-1", email: "me@example.com", name: "Me" } as never);
    });

    it("sells only OpenEye's own packs (no Electrum packs listed or fetched)", async () => {
      fetchMock.mockImplementation(async () => new Response(JSON.stringify({ pricing_tiers: [{ id: "legacy-tier" }] }), { status: 200 }));
      const res = await call("GET", "/api/cred/pricing-tiers");
      expect(JSON.parse(res.body)).toEqual({ pricing_tiers: [{ id: "legacy-tier" }] });
      expect(fetchMock.mock.calls.some(([u]) => String(u).includes("shared=true"))).toBe(false);
    });

    it("checks out exactly as before (never shared: true)", async () => {
      await call("POST", "/api/cred/checkout", { pricing_tier_id: "tier-elec-5" });
      const [, init] = fetchMock.mock.calls.find(([u]) => String(u).includes("hosted-checkout")) as [string, RequestInit];
      expect(JSON.parse(String(init.body)).shared).toBeUndefined();
    });

    it("reads the balance with include_shared", async () => {
      await call("GET", "/api/cred/balance");
      const [url] = fetchMock.mock.calls[0] as [string];
      expect(url).toContain("include_shared=true");
    });

    it("grants no Electrum on user sync", async () => {
      await call("POST", "/api/cred/users", {});
      expect(fetchMock.mock.calls.some(([u]) => String(u).includes("/issue"))).toBe(false);
    });
  });

  describe("credit packs (CRED_CREDIT_TYPE_ID)", () => {
    const tiers = (list: unknown[]) =>
      fetchMock.mockImplementation(async () => new Response(JSON.stringify({ pricing_tiers: list }), { status: 200 }));
    const ids = (body: string) => JSON.parse(body).pricing_tiers.map((t: { id: string }) => t.id);

    beforeEach(() => {
      process.env.CRED_CREDIT_TYPE_ID = "ct-openeye";
    });
    afterEach(() => {
      delete process.env.CRED_CREDIT_TYPE_ID;
      fetchMock.mockImplementation(async () => new Response(JSON.stringify({ ok: true }), { status: 200 }));
    });

    it("lists only OpenEye's packs", async () => {
      tiers([
        { id: "all", credit_type_ids: [] },
        { id: "ours", credit_type_ids: ["ct-openeye"] },
        { id: "other-app", credit_type_ids: ["ct-other"] },
      ]);
      const res = await call("GET", "/api/cred/pricing-tiers?credit_type_id=ct-other");
      const url = new URL(String(fetchMock.mock.calls[0][0]));
      expect(url.searchParams.getAll("credit_type_id")).toEqual(["ct-openeye"]);
      expect(ids(res.body)).toEqual(["ours"]);
    });

    it("falls back to all-types packs, never another app's", async () => {
      const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
      tiers([{ id: "all", credit_type_ids: [] }, { id: "other-app", credit_type_ids: ["ct-other"] }]);
      expect(ids((await call("GET", "/api/cred/pricing-tiers")).body)).toEqual(["all"]);
      expect(warn).toHaveBeenCalledOnce();
      warn.mockRestore();
    });

    it("buys OpenEye credits whatever type the browser names", async () => {
      await call("POST", "/api/cred/checkout", { pricing_tier_id: "t", credit_type_id: "ct-other" });
      expect(JSON.parse(String((fetchMock.mock.calls[0][1] as RequestInit).body)).credit_type_id).toBe("ct-openeye");
    });
  });

  describe("POST bodies", () => {
    it("forwards only the tier and same-origin return URLs to checkout", async () => {
      await call("POST", "/api/cred/checkout", {
        pricing_tier_id: "tier-1",
        success_url: "https://openeye.sh/dashboard/credits?purchase=success",
        cancel_url: "https://evil.example/phish",
        amount: 1_000_000,
        credits: 1_000_000,
        shared: true,
      });
      const [, init] = fetchMock.mock.calls.find(([u]) => String(u).includes("hosted-checkout")) as [string, RequestInit];
      const body = JSON.parse(String(init.body));
      expect(body.pricing_tier_id).toBe("tier-1");
      expect(body.success_url).toBe("https://openeye.sh/dashboard/credits?purchase=success");
      expect(body.cancel_url).toBe("https://openeye.sh/dashboard/credits");
      expect(body.amount).toBeUndefined();
      expect(body.credits).toBeUndefined();
      expect(body.shared).toBeUndefined();
      expect(body.user_id).toBe("user-1");
    });

    it("forwards only a name on user sync, with identity from the session", async () => {
      await call("POST", "/api/cred/users", { name: "Me", external_id: "someone-else", balance: 999 });
      const [, init] = fetchMock.mock.calls.find(([u]) => String(u).includes("/users")) as [string, RequestInit];
      const body = JSON.parse(String(init.body));
      expect(body.external_id).toBe("user-1");
      expect(body.balance).toBeUndefined();
      expect(body.name).toBe("Me");
    });

    it("rejects a non-object JSON body", async () => {
      const res = await call("POST", "/api/cred/checkout", [1, 2]);
      expect(res.statusCode).toBe(400);
    });
  });
});
