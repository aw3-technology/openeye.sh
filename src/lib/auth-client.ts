import { createAuthClient } from "better-auth/react";

/** Better Auth client; the server lives at /api/auth (api/auth.ts). */
const client = createAuthClient({
  baseURL: typeof window !== "undefined" ? window.location.origin : undefined,
  basePath: "/api/auth",
});

export interface SessionUser {
  id: string;
  email: string;
  name: string;
  image?: string | null;
  createdAt: Date | string;
}

export interface SessionInfo {
  /** Opaque session token; the `session.token` column Better Auth stores. */
  token: string;
  userId: string;
  expiresAt: Date | string;
}

type Result<T = unknown> = Promise<{ data: T | null; error: { message?: string; code?: string } | null }>;

/**
 * Typed facade over the methods the app uses. Better Auth's inferred client
 * types require `strict` TypeScript, which tsconfig.app.json does not enable,
 * so they collapse to `never` here.
 */
interface AuthClient {
  useSession(): { data: { user: SessionUser } | null; isPending: boolean };
  /** One-shot session fetch (GET /api/auth/get-session). `data` is null when signed out. */
  getSession(): Result<{ session: SessionInfo; user: SessionUser }>;
  signOut(): Result;
  signIn: {
    /** `callbackURL` is where the verification link lands if the email isn't confirmed yet. */
    email(body: { email: string; password: string; callbackURL?: string }): Result;
    social(body: { provider: "1profile" | "google" | "apple"; callbackURL?: string; errorCallbackURL?: string }): Result;
  };
  signUp: {
    /** `data.token` is null when the account must confirm its email first (api/_lib/auth.ts). */
    email(body: { email: string; password: string; name: string; callbackURL?: string }): Result<{ token: string | null }>;
  };
  /** Emails a reset link that lands on `redirectTo?token=...` (or `?error=INVALID_TOKEN`). */
  requestPasswordReset(body: { email: string; redirectTo: string }): Result;
  resetPassword(body: { newPassword: string; token: string }): Result;
  updateUser(body: { name?: string; image?: string | null }): Result;
  listAccounts(): Result<Array<{ providerId: string }>>;
}

export const authClient = client as unknown as AuthClient;
