// api/signin/1profile.ts and Better Auth's OAuth callback send failures back as /login?error=<code>.
export function oauthErrorMessage(code: string | null): string | null {
  if (!code) return null;
  if (code === "signin_unavailable") {
    return "Single sign-on is briefly unavailable. Try again in a moment, or use email and password.";
  }
  if (code === "access_denied") return "Sign-in was cancelled.";
  // The provider didn't report the email as verified, so it can't open the existing account.
  if (code === "account_not_linked") {
    return "An OpenEye account with this email already exists, but that sign-in couldn't confirm the address. Use \"Forgot password?\" to get in.";
  }
  // Email confirmation links (Better Auth /verify-email) come back with these.
  if (code === "TOKEN_EXPIRED" || code === "INVALID_TOKEN") {
    return "That confirmation link has expired or was already used. Sign in to get a new one.";
  }
  return "Sign-in didn't complete. Please try again.";
}

export const CAMERA_COMPANY_HINT =
  "Looking for OpenEye security cameras? That's a different company, at openeye.net.";

// Better Auth answers a wrong password and an unknown email the same way, so point at both fixes.
export function emailAuthErrorMessage(error: { code?: string; message?: string; status?: number }, isCloud: boolean): string {
  // api/_lib/auth.ts rate limits email sign-up (3 per hour) and sign-in per IP.
  if (error.status === 429) {
    return isCloud
      ? "Too many attempts from this network. Wait a while and try again, or use one of the sign-in buttons above."
      : "Too many attempts from this network. Wait a while and try again.";
  }
  if (error.code === "EMAIL_NOT_VERIFIED") {
    return "Confirm your email first. We've sent a new confirmation link; check your inbox and spam folder.";
  }
  if (error.code === "INVALID_EMAIL_OR_PASSWORD" || error.code === "USER_NOT_FOUND" || /user not found/i.test(error.message ?? "")) {
    const base = isCloud
      ? "Invalid email or password. If you signed up with Google, GitHub, Apple or Microsoft, use that button above; otherwise use \"Forgot password?\" or create an account below."
      : "Invalid email or password. Use \"Forgot password?\" or, if you're new, create an account below.";
    // Visitors searching "openeye login" for the security-camera company land here.
    return isCloud ? `${base} ${CAMERA_COMPANY_HINT}` : base;
  }
  return error.message || "Sign-in failed";
}
