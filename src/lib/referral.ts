/**
 * Referral links (`?ref=CODE`): the code is kept in the browser for 30 days
 * and applied once, server-side, after the person signs in (DashboardLayout →
 * api/cred.ts `referral/apply`). The server takes the user from the session.
 */
const KEY = "openeye-referral";
const TTL_MS = 30 * 24 * 3600 * 1000;
const CODE_RE = /^[A-Z0-9]{4,32}$/;

/** Stores `?ref=` from the current URL (first one wins until it is used or expires). */
export function captureReferralFromUrl(search = typeof window !== "undefined" ? window.location.search : "") {
  try {
    const code = new URLSearchParams(search).get("ref")?.trim().toUpperCase();
    if (!code || !CODE_RE.test(code)) return;
    if (getStoredReferral()) return;
    localStorage.setItem(KEY, JSON.stringify({ code, at: Date.now() }));
  } catch {
    // Storage blocked: the referral just isn't recorded.
  }
}

export function getStoredReferral(now = Date.now()): string | null {
  try {
    const raw = localStorage.getItem(KEY);
    if (!raw) return null;
    const { code, at } = JSON.parse(raw) as { code?: string; at?: number };
    if (typeof code !== "string" || typeof at !== "number" || now - at > TTL_MS) {
      localStorage.removeItem(KEY);
      return null;
    }
    return code;
  } catch {
    return null;
  }
}

export function clearStoredReferral() {
  try {
    localStorage.removeItem(KEY);
  } catch {
    // ignore
  }
}
