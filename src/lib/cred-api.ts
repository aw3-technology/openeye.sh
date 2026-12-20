import type {
  CreditBalance,
  CreditTransaction,
  PricingTier,
  CheckoutSession,
} from "@/types/credits";

const REQUEST_TIMEOUT_MS = 15_000;

async function request<T>(
  subPath: string,
  options?: RequestInit,
): Promise<T> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), REQUEST_TIMEOUT_MS);

  if (options?.signal) {
    if (options.signal.aborted) controller.abort(options.signal.reason);
    else options.signal.addEventListener("abort", () => controller.abort(options.signal!.reason), { once: true });
  }

  try {
    // Same-origin proxy (api/cred.ts); auth is the session cookie.
    const res = await fetch(`/api/cred/${subPath}`, {
      ...options,
      credentials: "same-origin",
      headers: {
        "Content-Type": "application/json",
        ...(typeof window !== "undefined"
          ? { "x-signup-url": window.location.href }
          : {}),
        ...(options?.headers as Record<string, string> || {}),
      },
      signal: controller.signal,
    });

    if (!res.ok) {
      const body = await res.text();
      throw new Error(`cred API error ${res.status}: ${body}`);
    }
    return res.json();
  } catch (err) {
    if (err instanceof DOMException && err.name === "AbortError") {
      if (options?.signal?.aborted) throw new Error("Request aborted");
      throw new Error("Request timed out");
    }
    throw err;
  } finally {
    clearTimeout(timer);
  }
}

export const credApi = {
  /** Create or get user in Cred (POST /users) */
  syncUser(email?: string, name?: string) {
    return request<{ user: unknown; created: boolean }>("users", {
      method: "POST",
      body: JSON.stringify({
        email,
        name,
      }),
    });
  },

  /** GET /balance?user_id=... or ?email=... */
  getBalance(email?: string) {
    const param = email ? `email=${encodeURIComponent(email)}` : "";
    return request<CreditBalance>(`balance${param ? `?${param}` : ""}`);
  },



  /** POST /checkout → routed to hosted-checkout by proxy */
  createCheckout(tierId: string, successUrl: string, cancelUrl: string, userEmail?: string) {
    return request<CheckoutSession>("checkout", {
      method: "POST",
      body: JSON.stringify({
        pricing_tier_id: tierId,
        user_email: userEmail,
        success_url: successUrl,
        cancel_url: cancelUrl,
      }),
    });
  },

  /** GET /pricing-tiers */
  getPricingTiers() {
    return request<{ pricing_tiers: PricingTier[] }>("pricing-tiers");
  },

  /** The signed-in user's referral code and OpenEye's program amounts (api/cred.ts). */
  getReferral() {
    return request<{
      referral_code: string | null;
      settings: { is_active: boolean; referrer_credits: number; referee_credits: number } | null;
    }>("referral");
  },

  /** Applies a stored `?ref=` code once after sign-in; refusals come back as `applied: false`. */
  applyReferral(referralCode: string) {
    return request<{ applied: boolean; referee_credits?: number; reason?: string }>("referral/apply", {
      method: "POST",
      body: JSON.stringify({ referral_code: referralCode }),
    });
  },

  /** GET /transactions */
  getTransactions(page = 0, pageSize = 20) {
    return request<{ data: CreditTransaction[]; has_more: boolean }>(
      `transactions?offset=${page * pageSize}&limit=${pageSize}`,
    );
  },
};
