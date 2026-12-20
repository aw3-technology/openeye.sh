// @vitest-environment node
/**
 * 1Profile sign-in failed with account_not_linked for accounts whose email was
 * never confirmed (2026-12-19). A provider-verified email now claims them; an
 * unverified one must not touch the account.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";

const { query, genericOAuth } = vi.hoisted(() => ({
  query: vi.fn(async () => ({ rowCount: 1 })),
  genericOAuth: vi.fn((_options: unknown) => ({ id: "generic-oauth" })),
}));
vi.mock("better-auth", () => ({ betterAuth: (options: unknown) => ({ options, $context: Promise.resolve({}) }) }));
vi.mock("better-auth/plugins", () => ({ genericOAuth }));
vi.mock("../../../api/_lib/db.js", () => ({ pool: { query } }));
vi.stubGlobal("fetch", vi.fn(async () => new Response("{}")));

type MapProfile = (profile: Record<string, unknown>) => Promise<unknown>;

describe("1Profile sign-in on an unconfirmed account", () => {
  let mapProfileToUser: MapProfile;
  beforeEach(async () => {
    vi.resetModules();
    genericOAuth.mockClear();
    await (await import("../../../api/_lib/auth")).getAuth();
    const [options] = genericOAuth.mock.calls[0] as unknown as [{ config: [{ mapProfileToUser: MapProfile }] }];
    mapProfileToUser = options.config[0].mapProfileToUser;
    query.mockClear();
  });

  it("claims the account and drops its old password and sessions", async () => {
    await mapProfileToUser({ email: "A@Example.com", emailVerified: true });
    const [sql, params] = query.mock.calls[0] as unknown as [string, string[]];
    expect(params).toEqual(["a@example.com"]);
    expect(sql).toContain('not "emailVerified"');
    expect(sql).toContain("\"providerId\" = 'credential'");
    expect(sql).toContain('delete from "session"');
  });

  it.each([false, undefined, "true"])("does nothing when emailVerified is %s", async (emailVerified) => {
    await mapProfileToUser({ email: "a@example.com", emailVerified });
    expect(query).not.toHaveBeenCalled();
  });
});

describe.each([
  ["google", "GOOGLE", [true], [false, undefined, "true"]],
  ["apple", "APPLE", [true, "true"], [false, undefined, "false"]],
] as const)("%s sign-in on an unconfirmed account", (provider, envPrefix, verified, unverified) => {
  let mapProfileToUser: MapProfile;
  beforeEach(async () => {
    vi.resetModules();
    vi.stubEnv(`${envPrefix}_CLIENT_ID`, "id");
    vi.stubEnv(`${envPrefix}_CLIENT_SECRET`, "secret");
    const auth = (await (await import("../../../api/_lib/auth")).getAuth()) as unknown as {
      options: { socialProviders: Record<string, { mapProfileToUser: MapProfile }> };
    };
    vi.unstubAllEnvs();
    mapProfileToUser = auth.options.socialProviders[provider].mapProfileToUser;
    query.mockClear();
  });

  it.each(verified)("claims the account when email_verified is %s", async (email_verified) => {
    await mapProfileToUser({ email: "A@Example.com", email_verified });
    expect((query.mock.calls[0] as unknown as [string, string[]])[1]).toEqual(["a@example.com"]);
  });

  it.each(unverified)("does nothing when email_verified is %s", async (email_verified) => {
    await mapProfileToUser({ email: "a@example.com", email_verified });
    expect(query).not.toHaveBeenCalled();
  });
});
