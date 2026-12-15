import { useState } from "react";
import { Check, Copy, Gift } from "lucide-react";
import { toast } from "sonner";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { useReferral } from "@/hooks/useCredits";
import { copyText } from "@/lib/clipboard";

/** The signed-in user's referral link; amounts come from cred.diy's OpenEye program. */
export function ReferralCard() {
  const referral = useReferral();
  const [copied, setCopied] = useState(false);
  const code = referral.data?.referral_code;
  const settings = referral.data?.settings;

  if (referral.isError || (!referral.isLoading && (!code || !settings?.is_active))) return null;

  const link = code ? `${window.location.origin}/?ref=${encodeURIComponent(code)}` : "";

  const copy = async () => {
    if (!link) return;
    if (await copyText(link)) {
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } else {
      toast.error("Couldn't copy — select the link and copy it instead.");
    }
  };

  return (
    <Card>
      <CardContent className="flex flex-col gap-4 py-6 sm:flex-row sm:items-center">
        <div className="flex h-12 w-12 shrink-0 items-center justify-center rounded-full bg-primary/10">
          <Gift className="h-6 w-6 text-primary" />
        </div>
        <div className="min-w-0 flex-1 space-y-1">
          <h2 className="text-lg font-medium">Invite a friend</h2>
          <p className="text-sm text-muted-foreground">
            {settings
              ? `You get ${settings.referrer_credits.toLocaleString()} credits and they get ${settings.referee_credits.toLocaleString()} when they sign up with your link.`
              : "Loading your referral link…"}
          </p>
          <div className="flex gap-2 pt-1">
            <Input
              readOnly
              value={link}
              aria-label="Your referral link"
              className="font-mono text-xs"
              onFocus={(e) => e.currentTarget.select()}
            />
            <Button type="button" variant="secondary" onClick={copy} disabled={!link} className="shrink-0 gap-1.5">
              {copied ? <Check className="h-3.5 w-3.5" /> : <Copy className="h-3.5 w-3.5" />}
              {copied ? "Copied" : "Copy"}
            </Button>
          </div>
        </div>
      </CardContent>
    </Card>
  );
}
