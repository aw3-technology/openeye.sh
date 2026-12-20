import { betterAuth } from "better-auth";
import { genericOAuth } from "better-auth/plugins";
import type { SocialProviders } from "better-auth/social-providers";
import { claimUnverifiedAccount } from "./claim-account.js";
import { pool } from "./db.js";
import { actionEmail, emailConfigured, sendEmail } from "./email.js";

const ONEPROFILE_ISSUER =
  process.env.ONEPROFILE_ISSUER || "https://lluoavnspwejosiuqymg.supabase.co/functions/v1/oauth";
const ONEPROFILE_DISCOVERY_URL = `${ONEPROFILE_ISSUER}/.well-known/openid-configuration`;

// Better Auth fetches the discovery document once while it initializes and, if
// that fails, skips the provider until the next 1Profile sign-in retries it. On
// Vercel the first outbound fetch of a fresh instance often fails within ~10 ms
// ("TypeError: fetch failed") and the next one works, so warm the connection
// first, with one retry, and log the underlying cause if both attempts fail.
async function warmOneProfileDiscovery() {
  for (let attempt = 1; attempt <= 2; attempt++) {
    try {
      const res = await fetch(ONEPROFILE_DISCOVERY_URL, { signal: AbortSignal.timeout(3_000) });
      await res.arrayBuffer();
      if (!res.ok) console.warn(`[auth] 1Profile discovery returned HTTP ${res.status}`);
      return;
    } catch (err) {
      if (attempt === 2) {
        console.warn(`[auth] 1Profile discovery failed twice: ${err}; cause: ${(err as { cause?: unknown }).cause}`);
      }
    }
  }
}
const vercelHost =
  process.env.VERCEL_ENV === "production"
    ? process.env.VERCEL_PROJECT_PRODUCTION_URL
    : process.env.VERCEL_BRANCH_URL || process.env.VERCEL_URL;

// Used for OAuth callback URLs. Set BETTER_AUTH_URL=https://openeye.sh in production.
const baseURL = process.env.BETTER_AUTH_URL || (vercelHost ? `https://${vercelHost}` : "http://localhost:8080");

// Social providers are only enabled when their credentials are configured.
// Each one, like 1Profile below, claims an unconfirmed local account for an
// email the provider reports as verified (claim-account.ts). Better Auth runs
// mapProfileToUser before it looks up the account to link, and refuses to link
// to an unconfirmed one (requireLocalEmailVerified), answering account_not_linked.
const socialProviders: SocialProviders = {};
if (process.env.GOOGLE_CLIENT_ID && process.env.GOOGLE_CLIENT_SECRET) {
  socialProviders.google = {
    clientId: process.env.GOOGLE_CLIENT_ID,
    clientSecret: process.env.GOOGLE_CLIENT_SECRET,
    mapProfileToUser: async (profile) => {
      if (profile.email_verified === true) await claimUnverifiedAccount(profile.email);
      return {};
    },
  };
}
if (process.env.APPLE_CLIENT_ID && process.env.APPLE_CLIENT_SECRET) {
  socialProviders.apple = {
    clientId: process.env.APPLE_CLIENT_ID,
    clientSecret: process.env.APPLE_CLIENT_SECRET,
    mapProfileToUser: async (profile) => {
      // Apple sends email_verified as true or "true".
      if (String(profile.email_verified) === "true" && typeof profile.email === "string") {
        await claimUnverifiedAccount(profile.email);
      }
      return {};
    },
  };
}

/**
 * Sign in with 1Profile (OIDC). OpenEye is a public client (PKCE, no secret), registered
 * with redirect URIs <origin>/api/auth/callback/1profile for openeye.sh and localhost:8080.
 * Better Auth fetches the discovery document when an instance with it initializes.
 */
const oneProfilePlugin = () =>
  genericOAuth({
    config: [
      {
        providerId: "1profile",
        discoveryUrl: ONEPROFILE_DISCOVERY_URL,
        clientId: process.env.ONEPROFILE_CLIENT_ID ?? "client_5239446173344611bdddf84a23d4cf2b",
        tokenEndpointAuth: { method: "none" },
        pkce: true,
        scopes: ["openid", "email", "profile"],
        // Runs once the ID token is verified and before Better Auth looks up
        // the local account to link, which must have a confirmed email.
        mapProfileToUser: async (profile) => {
          if (profile.emailVerified === true && typeof profile.email === "string") {
            await claimUnverifiedAccount(profile.email);
          }
          return {};
        },
      },
    ],
  });

/**
 * `oneProfile: false` builds an instance without the 1Profile provider, for reading
 * sessions only (see getSessionAuth).
 */
function createAuth({ oneProfile = true }: { oneProfile?: boolean } = {}) {
  return betterAuth({
    database: pool,
    baseURL,
    basePath: "/api/auth",
    secret: process.env.BETTER_AUTH_SECRET,
    trustedOrigins: [
      "https://openeye.sh",
      "https://www.openeye.sh",
      "https://appleid.apple.com",
      "https://1profile.com",
      "http://localhost:3000",
      "http://localhost:8080",
      // Production alias and preview deployments of the openeye project
      "https://openeye-*-aw3technologys-projects.vercel.app",
      ...[process.env.VERCEL_PROJECT_PRODUCTION_URL, process.env.VERCEL_BRANCH_URL, process.env.VERCEL_URL]
        .filter(Boolean)
        .map((host) => `https://${host}`),
    ],
    emailAndPassword: {
      enabled: true,
      minPasswordLength: 6,
      // With a mail sender (RESEND_API_KEY, api/_lib/email.ts) new email
      // accounts must confirm their address before they can sign in; an
      // unverified sign-in gets a fresh link (sendOnSignIn below).
      requireEmailVerification: emailConfigured(),
      resetPasswordTokenExpiresIn: 3600,
      revokeSessionsOnPasswordReset: true,
      sendResetPassword: async ({ user, url }) => {
        await sendEmail(
          actionEmail({
            to: user.email,
            subject: "Reset your OpenEye password",
            intro: "Someone asked to reset the password for your OpenEye account. Choose a new one with the button below; the link works for one hour.",
            button: "Choose a new password",
            url,
            footer: "If you didn't ask for this, ignore this email; your password stays the same.",
          }),
        );
      },
    },
    emailVerification: {
      sendOnSignUp: true,
      sendOnSignIn: true,
      autoSignInAfterVerification: true,
      expiresIn: 24 * 3600,
      sendVerificationEmail: async ({ user, url }) => {
        await sendEmail(
          actionEmail({
            to: user.email,
            subject: "Confirm your email for OpenEye",
            intro: "Confirm this address to finish creating your OpenEye account. The link works for 24 hours.",
            button: "Confirm email",
            url,
            footer: "If you didn't create an OpenEye account, ignore this email.",
          }),
        );
      },
    },
    socialProviders,
    // Per-IP limits in Postgres, so they hold across function instances. They
    // cap throwaway sign-ups (an automated prober made 11 in 9 h on 2026-11-27)
    // and how often the reset and verification emails can be triggered.
    rateLimit: {
      enabled: process.env.VERCEL_ENV === "production" || process.env.OPENEYE_AUTH_RATE_LIMIT === "true",
      storage: "database",
      window: 60,
      max: 100,
      customRules: {
        // Every page load calls this. The limiter would query Postgres (and wake
        // Neon) even for visitors without a session cookie, who otherwise need
        // no database at all.
        "/get-session": false,
        "/sign-up/email": { window: 3600, max: 3 },
        "/sign-in/email": { window: 300, max: 10 },
        "/request-password-reset": { window: 3600, max: 5 },
        "/send-verification-email": { window: 3600, max: 5 },
      },
    },
    plugins: oneProfile ? [oneProfilePlugin()] : [],
    account: {
      // Users imported from Lovable Cloud have no password; let them sign in
      // with 1Profile/Google/Apple on the same email and get linked to their account.
      // 1Profile verifies emails, so linking on it is safe.
      accountLinking: { enabled: true, trustedProviders: ["1profile", "google", "apple"] },
    },
    advanced: {
      database: {
        // Keep UUID ids so imported Supabase user ids stay valid.
        generateId: () => crypto.randomUUID(),
        // db/schema.sql (npm run db:migrate) owns the schema. Better Auth's runtime
        // check introspects it on every cold start (~1.7 s) without the request
        // awaiting it, so a suspended instance cut it off and logged "Could not
        // validate the database schema" 5x on 2026-11-24..25 with a healthy schema.
        // Keep it where it is cheap and useful: local dev and tests.
        validateSchema: process.env.VERCEL_ENV !== "production",
      },
    },
  });
}

export type Auth = ReturnType<typeof createAuth>;
export type Session = Auth["$Infer"]["Session"];

const SLOW_INIT_MS = 2_000;

let ready: Promise<Auth> | undefined;

/**
 * Better Auth, initialized inside the calling request. Building it at module
 * load let Vercel suspend a pre-warmed instance mid-init: on 2026-11-25 one
 * 1Profile discovery fetch started 13:39, failed after the instance thawed and
 * left 1Profile sign-in disabled until a retry. Awaiting $context here (which
 * includes discovery) keeps that work within a live request.
 */
let sessionReady: Promise<Auth> | undefined;

/**
 * Better Auth for reading sessions (requireUser, GET /api/auth/get-session with a
 * cookie). Same secret, database and cookies as getAuth(), without the 1Profile
 * provider, whose discovery fetch made the first signed-in request on a fresh
 * instance wait ~1.8 s ("[auth] slow init: 1Profile warm-up 1743 ms", 2026-12-19)
 * for something only sign-in and its callback use.
 */
export function getSessionAuth(): Promise<Auth> {
  sessionReady ??= (async () => {
    const auth = createAuth({ oneProfile: false });
    await auth.$context;
    return auth;
  })().catch((err) => {
    sessionReady = undefined;
    throw err;
  });
  return sessionReady;
}

export function getAuth(): Promise<Auth> {
  ready ??= (async () => {
    const start = Date.now();
    await warmOneProfileDiscovery();
    const warmed = Date.now();
    const auth = createAuth();
    await auth.$context;
    const done = Date.now();
    // Some first requests took 5-8 s on 2026-12-01 with nothing logged to say why.
    if (done - start > SLOW_INIT_MS) {
      console.warn(`[auth] slow init: 1Profile warm-up ${warmed - start} ms, Better Auth ${done - warmed} ms`);
    }
    return auth;
  })().catch((err) => {
    ready = undefined;
    throw err;
  });
  return ready;
}
