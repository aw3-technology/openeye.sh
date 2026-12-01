/**
 * Transactional email through Resend's REST API (no SDK). RESEND_API_KEY is a
 * sensitive Vercel production env var; EMAIL_FROM is the sender on a domain
 * verified in that Resend account (aw3.tech). Without a key (local dev,
 * previews) mail is not sent and api/_lib/auth.ts doesn't require verification.
 */

const RESEND_URL = "https://api.resend.com/emails";
const DEFAULT_FROM = "OpenEye <noreply@aw3.tech>";

export function emailConfigured(): boolean {
  return Boolean(process.env.RESEND_API_KEY);
}

export interface Email {
  to: string;
  subject: string;
  text: string;
  html: string;
}

export async function sendEmail(email: Email): Promise<void> {
  const key = process.env.RESEND_API_KEY;
  if (!key) {
    // Dev only: the link is in the text body, so log it instead of sending.
    console.info(`[email] RESEND_API_KEY unset; not sending "${email.subject}" to ${email.to}:\n${email.text}`);
    return;
  }
  const res = await fetch(RESEND_URL, {
    method: "POST",
    headers: { Authorization: `Bearer ${key}`, "Content-Type": "application/json" },
    body: JSON.stringify({ from: process.env.EMAIL_FROM || DEFAULT_FROM, ...email }),
    signal: AbortSignal.timeout(10_000),
  });
  if (!res.ok) {
    const detail = (await res.text()).slice(0, 300);
    throw new Error(`Resend returned HTTP ${res.status}: ${detail}`);
  }
}

const escapeHtml = (s: string) =>
  s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");

/** A one-button email: heading, a sentence, the link as a button and as text, and a footer line. */
export function actionEmail(opts: { to: string; subject: string; intro: string; button: string; url: string; footer: string }): Email {
  const url = escapeHtml(opts.url);
  return {
    to: opts.to,
    subject: opts.subject,
    text: `${opts.intro}\n\n${opts.url}\n\n${opts.footer}\n\nOpenEye · https://openeye.sh`,
    html: `<!doctype html><html><body style="margin:0;padding:32px 16px;background:#f6f6f4;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Helvetica,Arial,sans-serif;color:#1a1a1a">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr><td align="center">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:480px;background:#ffffff;border-radius:12px;padding:32px">
<tr><td style="font-size:13px;letter-spacing:.08em;text-transform:uppercase;color:#6b6b6b">OpenEye</td></tr>
<tr><td style="padding-top:16px;font-size:20px;font-weight:600">${escapeHtml(opts.subject)}</td></tr>
<tr><td style="padding-top:12px;font-size:15px;line-height:1.5">${escapeHtml(opts.intro)}</td></tr>
<tr><td style="padding-top:24px"><a href="${url}" style="display:inline-block;background:#1a1a1a;color:#ffffff;text-decoration:none;font-size:15px;font-weight:500;padding:12px 20px;border-radius:8px">${escapeHtml(opts.button)}</a></td></tr>
<tr><td style="padding-top:24px;font-size:13px;line-height:1.5;color:#6b6b6b">Or paste this link into your browser:<br><a href="${url}" style="color:#6b6b6b;word-break:break-all">${url}</a></td></tr>
<tr><td style="padding-top:24px;font-size:13px;line-height:1.5;color:#6b6b6b">${escapeHtml(opts.footer)}</td></tr>
</table></td></tr></table></body></html>`,
  };
}
