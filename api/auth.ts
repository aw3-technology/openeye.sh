import type { IncomingMessage, ServerResponse } from "node:http";
import { waitUntil } from "@vercel/functions";
import { restoreRewrittenUrl, sendJson } from "./_lib/http.js";

// Better Auth is imported on demand: loading it takes ~1.2 s of a fresh
// instance's start (coldStartDurationMs 1.1-1.4 s here vs 0.45 s for /mcp on
// 2026-12-06), and anonymous session checks, most of this route's traffic,
// never need it.
type NodeHandler = (req: IncomingMessage, res: ServerResponse) => Promise<void>;
let authHandler: Promise<NodeHandler> | undefined;
let sessionHandler: Promise<NodeHandler> | undefined;
type AuthModule = typeof import("./_lib/auth.js");
const nodeHandler = (load: (m: AuthModule) => ReturnType<AuthModule["getAuth"]>) =>
  Promise.all([import("better-auth/node"), import("./_lib/auth.js").then(load)]).then(([{ toNodeHandler }, auth]) =>
    toNodeHandler(auth),
  );
function getAuthHandler() {
  authHandler ??= nodeHandler((m) => m.getAuth()).catch((err) => {
    authHandler = undefined; // retry on the next request
    throw err;
  });
  return authHandler;
}
/** Answers session checks without waiting for 1Profile discovery (getSessionAuth). */
function getSessionHandler() {
  sessionHandler ??= nodeHandler((m) => m.getSessionAuth()).catch((err) => {
    sessionHandler = undefined;
    throw err;
  });
  return sessionHandler;
}

// The session cookie names getSessionCookie() from better-auth/cookies accepts
// with our config (default "better-auth" prefix, default cookie name). Matched
// here so the check doesn't load Better Auth.
const SESSION_COOKIE = /(?:^|;\s*)(?:__Secure-)?better-auth[.-]session_token=[^;\s]/;

const isSessionCheck = (req: IncomingMessage) =>
  req.method === "GET" && new URL(req.url || "/", "http://localhost").pathname === "/api/auth/get-session";

/** GET /api/auth/get-session from a visitor who has no session cookie. */
function isAnonymousSessionCheck(req: IncomingMessage) {
  return isSessionCheck(req) && !SESSION_COOKIE.test(req.headers.cookie ?? "");
}

export default async function handler(req: IncomingMessage, res: ServerResponse) {
  restoreRewrittenUrl(req, "/api/auth");
  // Every page load asks for the session. Without a cookie the answer is always
  // null, so don't make the visitor wait for Better Auth's init (1Profile
  // discovery; 5.3 s on one fresh instance on 2026-12-04). Init still runs, kept
  // alive by waitUntil, so a sign-in that follows finds it ready.
  if (isAnonymousSessionCheck(req)) {
    sendJson(res, 200, null);
    // Start init only once the answer is out: loading Better Auth blocks the
    // thread for ~1 s, and started earlier it held this response back with it
    // (cold ttfb 1.4 s with a 0.3 s cold start, 2026-12-06).
    const sent = new Promise((resolve) => {
      res.once("finish", resolve);
      res.once("close", resolve);
    });
    waitUntil(sent.then(getAuthHandler).then(
      () => undefined,
      (err) => console.error("[auth] background init failed:", err),
    ));
    return;
  }
  // A signed-in page load: read the session without the 1Profile provider.
  if (isSessionCheck(req)) return (await getSessionHandler())(req, res);
  return (await getAuthHandler())(req, res);
}
