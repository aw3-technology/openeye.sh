/**
 * OpenEye's referral program, run by cred.diy: the code, the referral record
 * and both payouts live there. OpenEye shares a cred project with other AW3
 * apps, so EVERY call names OpenEye's credit type (CRED_CREDIT_TYPE_ID) — that
 * selects OpenEye's own program, paid in OpenEye credits. A call without it
 * would hit the project's default program and pay another app's credits, so
 * with no credit type configured the referral routes refuse instead.
 *
 * The cred user id is the Better Auth user id, the same one api/cred.ts and
 * api/_lib/credits.ts use for the wallet.
 */
import { HttpError } from "./http.js";

const CRED_API_BASE = process.env.CRED_API_BASE || "https://eutdgemlrpvnxfkkpvlu.supabase.co/functions/v1";
const APP_ORIGIN = process.env.CRED_APP_ORIGIN || "https://openeye.sh";

/** A referral code only counts for an account this new (it is a signup reward). */
export const REFERRAL_WINDOW_MS = 14 * 24 * 3600 * 1000;

/** cred's codes are 8 of A–Z0–9; accept a little slack, reject anything else unsent. */
const CODE_RE = /^[A-Z0-9]{4,32}$/;

export interface ReferralUser {
  id: string;
  email?: string | null;
  emailVerified?: boolean | null;
  createdAt?: Date | string | null;
}

export interface ReferralSettings {
  is_active: boolean;
  referrer_credits: number;
  referee_credits: number;
}

function creditTypeId(): string {
  const id = process.env.CRED_CREDIT_TYPE_ID;
  const key = process.env.CRED_API_KEY;
  if (!id || !key) throw new HttpError(503, "Referrals are not configured");
  return id;
}

async function cred<T>(path: string, init: { method?: string; body?: Record<string, unknown> } = {}) {
  const res = await fetch(`${CRED_API_BASE}/credits-api/${path}`, {
    method: init.method ?? "GET",
    headers: {
      "Content-Type": "application/json",
      "x-api-key": process.env.CRED_API_KEY ?? "",
      "x-app-origin": APP_ORIGIN,
    },
    body: init.body ? JSON.stringify(init.body) : undefined,
  });
  const data = (await res.json().catch(() => ({}))) as T & { error?: string; code?: string };
  return { ok: res.ok, status: res.status, data };
}

export function normalizeReferralCode(value: unknown): string | null {
  if (typeof value !== "string") return null;
  const code = value.trim().toUpperCase();
  return CODE_RE.test(code) ? code : null;
}

/** The signed-in user's code and OpenEye's program amounts (null when off). */
export async function getReferral(user: ReferralUser): Promise<{ referral_code: string | null; settings: ReferralSettings | null }> {
  const ct = creditTypeId();
  const [settingsRes, codeRes] = await Promise.all([
    cred<{ settings: ReferralSettings | null }>(`referral-settings?credit_type_id=${encodeURIComponent(ct)}`),
    cred<{ referral_code?: string }>("referrals/generate-code", {
      method: "POST",
      body: { user_id: user.id, ...(user.email ? { email: user.email } : {}), credit_type_id: ct },
    }),
  ]);
  if (!settingsRes.ok) throw new HttpError(502, "Couldn't load the referral program");
  if (!codeRes.ok || !codeRes.data.referral_code) throw new HttpError(502, "Couldn't load your referral code");
  const s = settingsRes.data.settings;
  return {
    referral_code: codeRes.data.referral_code,
    settings: s
      ? { is_active: Boolean(s.is_active), referrer_credits: Number(s.referrer_credits) || 0, referee_credits: Number(s.referee_credits) || 0 }
      : null,
  };
}

export type ApplyOutcome =
  | { applied: true; referee_credits: number }
  | { applied: false; reason: "invalid_code" | "not_eligible" | "already_referred" | "self_referral" | "unavailable" };

/**
 * Applies a code the user arrived with. Never throws for an expected refusal:
 * the browser clears its stored code on any answer, and signup never waits on this.
 * Only new accounts with a verified email qualify (a referral is a signup reward).
 */
export async function applyReferral(user: ReferralUser, rawCode: unknown, now = Date.now()): Promise<ApplyOutcome> {
  const ct = creditTypeId();
  const code = normalizeReferralCode(rawCode);
  if (!code) return { applied: false, reason: "invalid_code" };
  const created = user.createdAt ? new Date(user.createdAt).getTime() : NaN;
  if (!user.emailVerified || !Number.isFinite(created) || now - created > REFERRAL_WINDOW_MS) {
    return { applied: false, reason: "not_eligible" };
  }
  const res = await cred<{ referee_credits_issued?: number }>("referrals/apply", {
    method: "POST",
    body: { user_id: user.id, ...(user.email ? { email: user.email } : {}), referral_code: code, credit_type_id: ct },
  });
  if (res.ok) return { applied: true, referee_credits: Number(res.data.referee_credits_issued) || 0 };
  switch (res.data.code) {
    case "ALREADY_REFERRED":
      return { applied: false, reason: "already_referred" };
    case "SELF_REFERRAL":
      return { applied: false, reason: "self_referral" };
    case "INVALID_REFERRAL_CODE":
      return { applied: false, reason: "invalid_code" };
    default:
      console.warn(`[referrals] apply refused (${res.status}${res.data.code ? ` ${res.data.code}` : ""})`);
      return { applied: false, reason: "unavailable" };
  }
}
