/**
 * Proxy to the Cred credits API for the dashboard. Injects the signed-in
 * user's identity and the server-side API key.
 *
 * Only read and purchase routes are exposed. Credits are deducted and
 * refunded server-side by the hosted API (api/_lib/credits.ts), never from
 * the browser — otherwise anyone could `issue` themselves credits.
 *
 * With Electrum on (ELECTRUM_ENABLED=true, api/_lib/electrum.ts) and a verified
 * email, the balance carries `shared_balance` (Electrum, read-only, shown apart
 * from OpenEye credits as the spending fallback). Nothing else changes: only
 * OpenEye's own packs are sold here (Electrum is bought on ZeusMCP), checkout and
 * user sync are exactly as before Electrum, and no Electrum is granted here.
 */
import type { IncomingMessage, ServerResponse } from "node:http";
import { handleError, pathSegments, readRawBody, restoreRewrittenUrl, sendJson } from "./_lib/http.js";
import { requireUser } from "./_lib/session.js";
import { electrumEmail } from "./_lib/electrum.js";
import { applyReferral, getReferral } from "./_lib/referrals.js";

const CRED_API_BASE = process.env.CRED_API_BASE || "https://eutdgemlrpvnxfkkpvlu.supabase.co/functions/v1";

/** App origin used for Cred first-touch attribution. */
const APP_ORIGIN = process.env.CRED_APP_ORIGIN || "https://openeye.sh";

const SLOW_UPSTREAM_MS = 3_000;

/** Allowed proxy routes and their method. */
const ROUTES: Record<string, "GET" | "POST"> = {
  balance: "GET",
  transactions: "GET",
  "pricing-tiers": "GET",
  users: "POST",
  checkout: "POST",
};

/**
 * A checkout return URL is kept only on this app's own origin (or the host the
 * request came in on, for previews); anything else falls back to the dashboard,
 * so a crafted checkout can't send a paying user to another site.
 */
function sameOriginUrl(value: unknown, allowedOrigins: string[], fallback: string) {
  if (typeof value !== "string") return fallback;
  try {
    const url = new URL(value);
    return allowedOrigins.includes(url.origin) ? url.toString() : fallback;
  } catch {
    return fallback;
  }
}

/**
 * The fields the dashboard sends (src/lib/cred-api.ts), and only those: price,
 * credit amount and similar fields come from the pricing tier on Cred's side,
 * never from the browser.
 */
function clientFields(path: string, parsed: Record<string, unknown>, req: IncomingMessage) {
  if (path === "users") return typeof parsed.name === "string" ? { name: parsed.name.slice(0, 200) } : {};
  const host = (req.headers["x-forwarded-host"] ?? req.headers.host) as string | undefined;
  const origins = [new URL(APP_ORIGIN).origin, ...(host ? [`https://${host.split(",")[0].trim()}`] : [])];
  // The return URLs src/pages/dashboard/Credits.tsx sends.
  const fallback = `${new URL(APP_ORIGIN).origin}/dashboard/credits`;
  return {
    pricing_tier_id: typeof parsed.pricing_tier_id === "string" ? parsed.pricing_tier_id : undefined,
    success_url: sameOriginUrl(parsed.success_url, origins, `${fallback}?purchase=success`),
    cancel_url: sameOriginUrl(parsed.cancel_url, origins, fallback),
  };
}

/**
 * OpenEye shares a Cred project with other apps, whose packs must not be sold
 * here. Asked for a credit type, Cred returns the packs restricted to it plus
 * those valid for every type in the project; keep only the restricted ones. If
 * OpenEye has none of its own, the all-types packs are still valid (checkout
 * names the credit type), so show those rather than nothing.
 */
function openEyePacks(tiers: { credit_type_ids?: unknown }[], creditTypeId: string) {
  const restrictedTo = (t: { credit_type_ids?: unknown }) => (Array.isArray(t.credit_type_ids) ? t.credit_type_ids : []);
  const own = tiers.filter((t) => restrictedTo(t).includes(creditTypeId));
  if (own.length) return own;
  const allTypes = tiers.filter((t) => restrictedTo(t).length === 0);
  console.warn(`[api/cred] no pricing tier is restricted to OpenEye's credit type; showing ${allTypes.length} all-types tiers`);
  return allTypes;
}

function targetUrl(path: string, search: URLSearchParams) {
  const qs = search.toString();
  const suffix = qs ? `?${qs}` : "";
  if (path === "checkout" || path.startsWith("checkout/")) {
    const rest = path.replace(/^checkout\/?/, "");
    return `${CRED_API_BASE}/hosted-checkout${rest ? `/${rest}` : ""}${suffix}`;
  }
  return `${CRED_API_BASE}/credits-api/${path}${suffix}`;
}

export default async function handler(req: IncomingMessage, res: ServerResponse) {
  restoreRewrittenUrl(req, "/api/cred");
  try {
    const user = await requireUser(req);
    const apiKey = process.env.CRED_API_KEY;
    if (!apiKey) return sendJson(res, 500, { error: "CRED_API_KEY not configured" });

    const { segments, query: search } = pathSegments(req, "/api/cred");
    const path = segments.join("/");
    const method = req.method || "GET";
    const userEmail = user.email || undefined;
    const creditTypeId = process.env.CRED_CREDIT_TYPE_ID;

    // Referral program (api/_lib/referrals.ts): always OpenEye's own credit type.
    if (path === "referral" || path === "referral/apply") {
      const want = path === "referral" ? "GET" : "POST";
      if (method !== want) return sendJson(res, 405, { error: "Not available" });
      res.setHeader("Cache-Control", "no-store");
      if (path === "referral") return sendJson(res, 200, await getReferral(user));
      let raw: { referral_code?: unknown } = {};
      try {
        raw = JSON.parse((await readRawBody(req, 2_000)).toString("utf8") || "{}");
      } catch {
        return sendJson(res, 400, { error: "Invalid JSON body" });
      }
      return sendJson(res, 200, await applyReferral(user, raw?.referral_code));
    }

    if (ROUTES[path] !== method) {
      return sendJson(res, ROUTES[path] ? 405 : 404, { error: "Not available" });
    }

    // Identity always comes from the session: drop any the client sent.
    search.delete("user_id");
    search.delete("email");
    if (path === "balance" || path === "transactions") {
      if (userEmail) search.set("email", userEmail);
      else search.set("user_id", user.id);
    }

    // Cred's account is shared by several apps: list only OpenEye's credits.
    if ((path === "pricing-tiers" || path === "transactions") && creditTypeId) search.set("credit_type_id", creditTypeId);

    // Electrum balance (read-only), for a verified email only.
    const sharedEmail = electrumEmail(user.email, user.emailVerified);
    if (path === "balance" && sharedEmail) {
      search.set("email", sharedEmail);
      search.set("include_shared", "true");
    }

    const upstreamUrl = targetUrl(path, search);
    let body: string | undefined;
    if (method === "POST") {
      const rawBody = (await readRawBody(req, 100_000)).toString("utf8");
      const signupUrl = (req.headers["x-signup-url"] as string | undefined) || APP_ORIGIN;
      try {
        const raw = rawBody ? JSON.parse(rawBody) : {};
        if (!raw || typeof raw !== "object" || Array.isArray(raw)) throw new Error("not an object");
        const parsed: Record<string, unknown> = clientFields(path, raw, req);
        // Purchases always land in OpenEye credits; Cred refuses another app's pack.
        if (path === "checkout" && creditTypeId) parsed.credit_type_id = creditTypeId;
        // Identity always comes from the session, never from the client.
        if (path === "users") parsed.external_id = user.id;
        parsed.user_id = user.id;
        if (userEmail) {
          parsed.user_email = userEmail;
          parsed.email = userEmail;
        }
        if (!parsed.name) parsed.name = user.name || userEmail?.split("@")[0];
        // Cred first-touch attribution (recorded once, never overwritten)
        if (!parsed.signup_url) parsed.signup_url = signupUrl;
        body = JSON.stringify(parsed);
      } catch {
        return sendJson(res, 400, { error: "Invalid JSON body" });
      }
    }

    const upstreamStart = Date.now();
    const upstream = await fetch(upstreamUrl, {
      method,
      headers: {
        "Content-Type": "application/json",
        "x-api-key": apiKey,
        "x-app-origin": APP_ORIGIN,
      },
      body,
    });

    const data = await upstream.text();
    const upstreamMs = Date.now() - upstreamStart;
    // The dashboard gives up after 15 s (src/lib/cred-api.ts).
    if (upstreamMs > SLOW_UPSTREAM_MS) console.warn(`[api/cred] slow upstream: ${method} ${path} took ${upstreamMs} ms`);
    // The caller only sees the status: a 500 on /transactions on 2026-12-20 left no trace of why.
    if (upstream.status >= 500) console.error(`[api/cred] upstream ${upstream.status}: ${method} ${path}`, data.slice(0, 300));
    if (data) {
      try {
        JSON.parse(data);
      } catch {
        console.error("[api/cred] upstream returned non-JSON:", data.substring(0, 500));
        return sendJson(res, 502, { error: "Upstream returned invalid response", status: upstream.status });
      }
    }

    // Filter balance response to configured credit type
    let responseData = data || "{}";
    if (path === "balance" && upstream.status === 200 && creditTypeId) {
      const parsed = JSON.parse(responseData);
      if (Array.isArray(parsed.balances)) {
        parsed.balances = parsed.balances.filter(
          (b: { credit_type_id?: string }) => b.credit_type_id === creditTypeId,
        );
        responseData = JSON.stringify(parsed);
      }
    }

    // Cred answers { transactions, limit, offset } with no total. The dashboard reads
    // { data, has_more }; rows of another app's credits are dropped even if Cred ignored
    // the filter (it listed Scrappy, QuickTube, Kavanah and Electrum rows on 2026-12-20).
    if (path === "transactions" && upstream.status === 200) {
      const parsed = JSON.parse(responseData);
      const rows: { credit_type_id?: string }[] = Array.isArray(parsed.transactions) ? parsed.transactions : [];
      const limit = Number(search.get("limit")) || rows.length;
      responseData = JSON.stringify({
        data: creditTypeId ? rows.filter((t) => t.credit_type_id === creditTypeId) : rows,
        has_more: rows.length >= limit && limit > 0,
      });
    }

    if (path === "pricing-tiers" && upstream.status === 200 && creditTypeId) {
      const parsed = JSON.parse(responseData);
      if (Array.isArray(parsed.pricing_tiers)) {
        parsed.pricing_tiers = openEyePacks(parsed.pricing_tiers, creditTypeId);
        responseData = JSON.stringify(parsed);
      }
    }

    res.statusCode = upstream.status;
    res.setHeader("Content-Type", "application/json");
    res.setHeader("Cache-Control", "no-store");
    res.end(responseData);
  } catch (err) {
    handleError(res, err, "api/cred");
  }
}
