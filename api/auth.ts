import type { IncomingMessage, ServerResponse } from "node:http";
import { waitUntil } from "@vercel/functions";
import { getSessionCookie } from "better-auth/cookies";
import { fromNodeHeaders, toNodeHandler } from "better-auth/node";
import { getAuth } from "./_lib/auth.js";
import { restoreRewrittenUrl, sendJson } from "./_lib/http.js";

let authHandler: ReturnType<typeof toNodeHandler> | undefined;

/** GET /api/auth/get-session from a visitor who has no session cookie. */
function isAnonymousSessionCheck(req: IncomingMessage) {
  const { pathname } = new URL(req.url || "/", "http://localhost");
  return req.method === "GET" && pathname === "/api/auth/get-session" && !getSessionCookie(fromNodeHeaders(req.headers));
}

export default async function handler(req: IncomingMessage, res: ServerResponse) {
  restoreRewrittenUrl(req, "/api/auth");
  // Every page load asks for the session. Without a cookie the answer is always
  // null, so don't make the visitor wait for Better Auth's init (1Profile
  // discovery; 5.3 s on one fresh instance on 2026-12-04). Init still runs, kept
  // alive by waitUntil, so a sign-in that follows finds it ready.
  if (isAnonymousSessionCheck(req)) {
    waitUntil(getAuth().catch((err) => console.error("[auth] background init failed:", err)));
    return sendJson(res, 200, null);
  }
  authHandler ??= toNodeHandler(await getAuth());
  return authHandler(req, res);
}
