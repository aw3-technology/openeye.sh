import type { IncomingMessage, ServerResponse } from "node:http";
import { waitUntil } from "@vercel/functions";
import { restoreRewrittenUrl, sendJson } from "./_lib/http.js";

// Better Auth is imported on demand: loading it takes ~1.2 s of a fresh
// instance's start (coldStartDurationMs 1.1-1.4 s here vs 0.45 s for /mcp on
// 2026-12-06), and anonymous session checks, most of this route's traffic,
// never need it.
type NodeHandler = (req: IncomingMessage, res: ServerResponse) => Promise<void>;
let authHandler: Promise<NodeHandler> | undefined;
const loadAuth = () => import("./_lib/auth.js").then((m) => m.getAuth());
function getAuthHandler() {
  authHandler ??= Promise.all([import("better-auth/node"), loadAuth()])
    .then(([{ toNodeHandler }, auth]) => toNodeHandler(auth))
    .catch((err) => {
      authHandler = undefined; // retry on the next request
      throw err;
    });
  return authHandler;
}

// The session cookie names getSessionCookie() from better-auth/cookies accepts
// with our config (default "better-auth" prefix, default cookie name). Matched
// here so the check doesn't load Better Auth.
const SESSION_COOKIE = /(?:^|;\s*)(?:__Secure-)?better-auth[.-]session_token=[^;\s]/;

/** GET /api/auth/get-session from a visitor who has no session cookie. */
function isAnonymousSessionCheck(req: IncomingMessage) {
  const { pathname } = new URL(req.url || "/", "http://localhost");
  return req.method === "GET" && pathname === "/api/auth/get-session" && !SESSION_COOKIE.test(req.headers.cookie ?? "");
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
  return (await getAuthHandler())(req, res);
}
