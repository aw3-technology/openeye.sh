import { Suspense, useEffect, useRef } from "react";
import { Outlet } from "react-router-dom";
import { SidebarProvider, SidebarInset, SidebarTrigger } from "@/components/ui/sidebar";
import { DashboardSidebar } from "./DashboardSidebar";
import { ConnectionStatus } from "./ConnectionStatus";
import { CreditBalanceBadge } from "./CreditBalanceBadge";
import { ThemeToggle } from "./ThemeToggle";
import { AgentDock } from "@/components/agent-dock/AgentDock";
import { AskAgentButton } from "@/components/agent-dock/AskAgentButton";
import { useSyncCredUser } from "@/hooks/useCredits";
import { useAuth } from "@/hooks/useAuth";
import { useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { credApi } from "@/lib/cred-api";
import { isCloudDeployment } from "@/lib/deployment-env";
import { clearStoredReferral, getStoredReferral } from "@/lib/referral";

export function DashboardLayout() {
  const { user, isDemo } = useAuth();
  const syncUser = useSyncCredUser();
  const lastSyncedId = useRef<string | null>(null);
  const qc = useQueryClient();
  // The agent needs openeye.sh's API. A self-hosted dashboard in demo mode has none.
  const hasAgent = isCloudDeployment() || (!!user && !isDemo);

  useEffect(() => {
    if (!user || isDemo) return; // the demo user has no credit account
    if (lastSyncedId.current === user.id) return;
    lastSyncedId.current = user.id;
    syncUser.mutate(undefined, {
      // A `?ref=` code from the landing visit is applied once, after the
      // credit account exists. Any answer clears it; failures never block.
      onSettled: () => {
        const code = getStoredReferral();
        if (!code) return;
        credApi
          .applyReferral(code)
          .then((r) => {
            clearStoredReferral();
            if (r.applied) {
              qc.invalidateQueries({ queryKey: ["credits"] });
              if (r.referee_credits) toast.success(`Referral applied: ${r.referee_credits} free credits added.`);
            }
          })
          .catch(() => {
            // Leave the code for the next visit; it expires after 30 days.
          });
      },
    });
    // Re-sync when user identity changes (e.g. sign-out / sign-in)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [user?.id, isDemo]);

  return (
    <SidebarProvider>
      <DashboardSidebar />
      {/* min-w-0: the page gives up width to the agent panel instead of overflowing. */}
      <SidebarInset className="min-w-0">
        <header className="sticky top-0 z-30 flex h-14 items-center gap-2 border-b border-foreground/[0.07] bg-background/80 px-4 backdrop-blur-sm">
          <SidebarTrigger />
          <div className="flex-1" />
          <ThemeToggle />
          <CreditBalanceBadge />
          <ConnectionStatus />
          {hasAgent && <AskAgentButton />}
        </header>
        <div className="flex-1 overflow-auto px-4 py-6 md:px-8 md:py-8">
          <div className="mx-auto w-full max-w-7xl">
            {/* Dashboard pages load lazily (App.tsx); keep the shell while one loads. */}
            <Suspense fallback={<div className="py-12 text-center text-sm text-muted-foreground" role="status">Loading…</div>}>
              <Outlet />
            </Suspense>
          </div>
        </div>
      </SidebarInset>
      {hasAgent && <AgentDock />}
    </SidebarProvider>
  );
}
