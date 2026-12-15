// @vitest-environment node
/**
 * Referrals (api/_lib/referrals.ts via api/cred.ts): every cred call names
 * OpenEye's credit type (without it cred pays the project's default program,
 * another app's credits), the user comes from the session, and only new,
 * verified accounts can apply a code.
 */
import { describe, it, expect, vi, beforeEach } from "vitest";
import { Readable } from "node:stream";

const sessionUser = {
  id: "user-1",
  email: "me@example.com",
  name: "Me",
  emailVerified: true,
  createdAt: new Date(),
};
vi.mock("../../../api/_lib/session.js", () => ({ requireUser: vi.fn(async () => sessionUser) }));

const { default: handler } = await import("../../../api/cred.ts");
const { applyReferral } = await import("../../../api/_lib/referrals.ts");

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

type Reply = { status: number; body: Record<string, unknown> };
let applyReply: Reply = { status: 200, body: { success: true, referee_credits_issued: 50 } };
const fetchMock = vi.fn(async (url: string, _init?: RequestInit) => {
  const u = String(url);
  if (u.includes("/referral-settings")) {
    return new Response(JSON.stringify({ settings: { is_active: true, referrer_credits: 100, referee_credits: 50 } }), { status: 200 });
  }
  if (u.includes("/referrals/generate-code")) return new Response(JSON.stringify({ referral_code: "ABCD1234" }), { status: 200 });
  if (u.includes("/referrals/apply")) return new Response(JSON.stringify(applyReply.body), { status: applyReply.status });
  return new Response("{}", { status: 404 });
});
const bodyOf = (i: number) => JSON.parse(String((fetchMock.mock.calls[i][1] as RequestInit).body));

describe("referrals", () => {
  beforeEach(() => {
    process.env.CRED_API_KEY = "server-key";
    process.env.CRED_CREDIT_TYPE_ID = "ct-openeye";
    sessionUser.createdAt = new Date();
    sessionUser.emailVerified = true;
    applyReply = { status: 200, body: { success: true, referee_credits_issued: 50 } };
    fetchMock.mockClear();
    vi.stubGlobal("fetch", fetchMock);
  });

  it("returns the user's code and OpenEye's program, scoped to its credit type", async () => {
    const res = await call("GET", "/api/cred/referral?user_id=victim");
    expect(res.statusCode).toBe(200);
    expect(JSON.parse(res.body)).toEqual({
      referral_code: "ABCD1234",
      settings: { is_active: true, referrer_credits: 100, referee_credits: 50 },
    });
    const settingsUrl = new URL(String(fetchMock.mock.calls.find((c) => String(c[0]).includes("referral-settings"))![0]));
    expect(settingsUrl.searchParams.get("credit_type_id")).toBe("ct-openeye");
    const gen = fetchMock.mock.calls.findIndex((c) => String(c[0]).includes("generate-code"));
    expect(bodyOf(gen)).toMatchObject({ user_id: "user-1", credit_type_id: "ct-openeye" });
  });

  it("applies with the session user and OpenEye's credit type, ignoring a spoofed user", async () => {
    const res = await call("POST", "/api/cred/referral/apply", { referral_code: "abcd1234", user_id: "victim" });
    expect(JSON.parse(res.body)).toEqual({ applied: true, referee_credits: 50 });
    expect(bodyOf(0)).toEqual({ user_id: "user-1", email: "me@example.com", referral_code: "ABCD1234", credit_type_id: "ct-openeye" });
  });

  it("refuses without a credit type rather than paying the project default", async () => {
    delete process.env.CRED_CREDIT_TYPE_ID;
    const res = await call("POST", "/api/cred/referral/apply", { referral_code: "ABCD1234" });
    expect(res.statusCode).toBe(503);
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("only new, verified accounts qualify", async () => {
    const old = { ...sessionUser, createdAt: new Date(Date.now() - 30 * 24 * 3600 * 1000) };
    expect(await applyReferral(old, "ABCD1234")).toEqual({ applied: false, reason: "not_eligible" });
    expect(await applyReferral({ ...sessionUser, emailVerified: false }, "ABCD1234")).toEqual({ applied: false, reason: "not_eligible" });
    expect(await applyReferral(sessionUser, "<script>")).toEqual({ applied: false, reason: "invalid_code" });
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("answers cred's refusals quietly", async () => {
    applyReply = { status: 400, body: { code: "ALREADY_REFERRED" } };
    expect(await applyReferral(sessionUser, "ABCD1234")).toEqual({ applied: false, reason: "already_referred" });
    applyReply = { status: 400, body: { code: "SELF_REFERRAL" } };
    expect(await applyReferral(sessionUser, "ABCD1234")).toEqual({ applied: false, reason: "self_referral" });
  });

  it("refuses the wrong method", async () => {
    expect((await call("POST", "/api/cred/referral")).statusCode).toBe(405);
    expect((await call("GET", "/api/cred/referral/apply")).statusCode).toBe(405);
  });
});
