// @vitest-environment node
import { afterEach, describe, expect, it, vi } from "vitest";
import { actionEmail, emailConfigured, sendEmail } from "../../../api/_lib/email";
import { emailAuthErrorMessage, oauthErrorMessage } from "@/lib/auth-errors";

const sample = () =>
  actionEmail({
    to: "a@example.com",
    subject: "Reset your OpenEye password",
    intro: "Choose a new one <now>.",
    button: "Choose a new password",
    url: "https://openeye.sh/api/auth/reset-password/tok?callbackURL=%2Freset-password&x=1",
    footer: "Ignore this if it wasn't you.",
  });

describe("actionEmail", () => {
  it("puts the link in both bodies and escapes HTML", () => {
    const email = sample();
    expect(email.text).toContain("https://openeye.sh/api/auth/reset-password/tok?callbackURL=%2Freset-password&x=1");
    expect(email.html).toContain('href="https://openeye.sh/api/auth/reset-password/tok?callbackURL=%2Freset-password&amp;x=1"');
    expect(email.html).toContain("Choose a new one &lt;now&gt;.");
    expect(email.html).not.toContain("<now>");
  });
});

describe("sendEmail", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.unstubAllEnvs();
  });

  it("posts to Resend with the key and sender", async () => {
    vi.stubEnv("RESEND_API_KEY", "re_test");
    vi.stubEnv("EMAIL_FROM", "OpenEye <noreply@aw3.tech>");
    const fetchMock = vi.fn().mockResolvedValue(new Response('{"id":"1"}', { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);

    expect(emailConfigured()).toBe(true);
    await sendEmail(sample());

    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("https://api.resend.com/emails");
    expect(init.headers.Authorization).toBe("Bearer re_test");
    const body = JSON.parse(init.body);
    expect(body).toMatchObject({ from: "OpenEye <noreply@aw3.tech>", to: "a@example.com", subject: "Reset your OpenEye password" });
  });

  it("throws on a Resend error so Better Auth reports it", async () => {
    vi.stubEnv("RESEND_API_KEY", "re_test");
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("domain not verified", { status: 403 })));
    await expect(sendEmail(sample())).rejects.toThrow(/HTTP 403/);
  });

  it("does not send without a key", async () => {
    vi.stubEnv("RESEND_API_KEY", "");
    const fetchMock = vi.fn();
    vi.stubGlobal("fetch", fetchMock);
    vi.spyOn(console, "info").mockImplementation(() => {});
    expect(emailConfigured()).toBe(false);
    await sendEmail(sample());
    expect(fetchMock).not.toHaveBeenCalled();
  });
});

describe("auth error messages", () => {
  it("explains an unverified sign-in", () => {
    expect(emailAuthErrorMessage({ code: "EMAIL_NOT_VERIFIED", status: 403 }, true)).toMatch(/Confirm your email/);
  });
  it("explains an expired confirmation link", () => {
    expect(oauthErrorMessage("TOKEN_EXPIRED")).toMatch(/expired/);
    expect(oauthErrorMessage("INVALID_TOKEN")).toMatch(/expired/);
  });
});
