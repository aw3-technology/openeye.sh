import { useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { authClient } from "@/lib/auth-client";
import { PageMeta } from "@/components/seo/PageMeta";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import logoHorizontal from "@/assets/openeye-logo-horizontal.png";
import logoHorizontalDark from "@/assets/openeye-logo-horizontal-dark.png";

/**
 * Landing page of the password reset email. Better Auth checks the emailed
 * token at /api/auth/reset-password/:token and redirects here with ?token=...
 * (or ?error=INVALID_TOKEN when it is unknown or expired).
 */
export default function ResetPasswordPage() {
  const location = useLocation();
  const navigate = useNavigate();
  const params = new URLSearchParams(location.search);
  const token = params.get("token");
  const linkError = params.get("error");

  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState(false);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!token) return;
    if (password !== confirm) return setError("The passwords don't match.");
    setLoading(true);
    setError(null);
    const { error } = await authClient.resetPassword({ newPassword: password, token });
    setLoading(false);
    if (error) {
      setError(
        error.code === "INVALID_TOKEN"
          ? "This reset link has expired or was already used. Request a new one from the sign-in page."
          : error.message || "Couldn't reset the password. Try again.",
      );
      return;
    }
    setDone(true);
  };

  const invalid = !token || !!linkError;

  return (
    <main className="flex min-h-screen items-center justify-center bg-background px-6 py-16">
      <PageMeta
        title="Reset password | OpenEye"
        description="Choose a new password for your OpenEye account."
        path="/reset-password"
        noindex
      />
      <div className="w-full max-w-sm">
        <Link to="/" className="mb-10 inline-flex">
          <img src={logoHorizontalDark} alt="OpenEye" className="h-6 logo-dark" />
          <img src={logoHorizontal} alt="OpenEye" className="h-6 logo-light" />
        </Link>
        <h1 className="font-display text-4xl font-light tracking-[-0.015em]">Choose a new password</h1>

        {done ? (
          <>
            <p className="mt-4 text-sm text-muted-foreground">
              Your password is changed and you've been signed out everywhere else. Sign in with the new one.
            </p>
            <Button className="mt-8 w-full h-11" onClick={() => navigate("/login", { replace: true })}>
              Go to sign in
            </Button>
          </>
        ) : invalid ? (
          <>
            <p role="alert" className="mt-4 text-sm text-destructive">
              This reset link has expired or was already used.
            </p>
            <p className="mt-2 text-sm text-muted-foreground">
              Request a new one with "Forgot password?" on the sign-in page. Links work for one hour.
            </p>
            <Button variant="outline" className="mt-8 w-full h-11" onClick={() => navigate("/login")}>
              Back to sign in
            </Button>
          </>
        ) : (
          <form onSubmit={handleSubmit} className="mt-8 space-y-4">
            <div className="space-y-2">
              <Label htmlFor="reset-password">New password</Label>
              <Input
                id="reset-password"
                type="password"
                autoComplete="new-password"
                placeholder="At least 6 characters"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                required
                minLength={6}
                className="h-11"
              />
            </div>
            <div className="space-y-2">
              <Label htmlFor="reset-confirm">Confirm new password</Label>
              <Input
                id="reset-confirm"
                type="password"
                autoComplete="new-password"
                value={confirm}
                onChange={(e) => setConfirm(e.target.value)}
                required
                minLength={6}
                className="h-11"
              />
            </div>
            <Button type="submit" disabled={loading} className="w-full h-11">
              {loading ? "One moment…" : "Set new password"}
            </Button>
            {error && (
              <p role="alert" className="text-sm text-center text-destructive">{error}</p>
            )}
          </form>
        )}
      </div>
    </main>
  );
}
