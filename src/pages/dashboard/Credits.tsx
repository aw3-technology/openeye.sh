import { useState, useEffect, useMemo } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import {
  Eye,
  Box,
  ScanSearch,
  Info,
} from "lucide-react";
import { toast } from "sonner";
import { useAuth } from "@/hooks/useAuth";
import {
  useCreditBalance,
  usePricingTiers,
  useCreditTransactions,
  useCreateCheckout,
} from "@/hooks/useCredits";
import { getTotalBalance } from "@/types/credits";
import { Card } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import type { PricingTier } from "@/types/credits";
import { PricingTierCard } from "@/components/dashboard/PricingTierCard";
import { CreditStats } from "@/components/dashboard/CreditStats";
import { TransactionHistory } from "@/components/dashboard/TransactionHistory";
import { ReferralCard } from "@/components/dashboard/ReferralCard";

export default function Credits() {
  const [searchParams, setSearchParams] = useSearchParams();
  const qc = useQueryClient();
  const { isDemo } = useAuth();
  const balance = useCreditBalance();
  const tiers = usePricingTiers();
  const checkout = useCreateCheckout();
  const [txPage, setTxPage] = useState(0);
  const transactions = useCreditTransactions(txPage);

  useEffect(() => {
    if (searchParams.get("purchase") === "success") {
      // Always refetch the actual balance from the server — the URL param
      // only triggers a refresh, it doesn't grant credits.
      qc.invalidateQueries({ queryKey: ["credits"] });
      toast.success("Purchase completed — refreshing balance.");
      setSearchParams({}, { replace: true });
    }
  }, [searchParams, setSearchParams, qc]);

  const handleBuy = (tier: PricingTier) => {
    const successUrl = `${window.location.origin}/dashboard/credits?purchase=success`;
    const cancelUrl = `${window.location.origin}/dashboard/credits`;
    checkout.mutate(
      { tierId: tier.id, successUrl, cancelUrl },
      {
        onSuccess: (data) => {
          window.location.href = data.url;
        },
      },
    );
  };

  const txStats = useMemo(() => {
    const txs = transactions.data?.data ?? [];
    let totalSpent = 0;
    let totalAdded = 0;
    const txCount = txs.length;
    for (const tx of txs) {
      if (tx.amount < 0) totalSpent += Math.abs(tx.amount);
      else totalAdded += tx.amount;
    }
    return { totalSpent, totalAdded, txCount };
  }, [transactions.data]);

  const currentBalance = getTotalBalance(balance.data);

  const creditCosts = [
    { endpoint: "POST /v1/detect", model: "RF-DETR", credits: 1, icon: Eye, status: "Live" },
    { endpoint: "POST /v1/detect + prompt", model: "OWLv2 (open vocabulary)", credits: 3, icon: Eye, status: "When listed in /v1/models" },
    { endpoint: "POST /v1/depth", model: "Depth Anything V2", credits: 2, icon: Box, status: "When listed in /v1/models" },
    { endpoint: "POST /v1/describe", model: "VLM (Qwen2.5-VL)", credits: 3, icon: ScanSearch, status: "Live" },
    { endpoint: "POST /v1/segment", model: "SAM 2", credits: 4, icon: Box, status: "When listed in /v1/models" },
    { endpoint: "POST /v1/ocr", model: "RapidOCR", credits: 2, icon: ScanSearch, status: "When listed in /v1/models" },
    { endpoint: "POST /v1/embed", model: "CLIP ViT-B/32 (per input)", credits: 1, icon: ScanSearch, status: "When listed in /v1/models" },
  ];

  return (
    <div className="space-y-6">
      <h1 className="font-display text-3xl font-light">Credits & Billing</h1>

      {isDemo && (
        <div className="flex items-start gap-3 rounded-lg border border-foreground/10 bg-card p-4">
          <Info className="mt-0.5 h-4 w-4 shrink-0 text-primary" />
          <div className="text-sm">
            <p className="font-medium">The demo has no credit account</p>
            <p className="mt-1 text-muted-foreground">
              <Link
                to="/login"
                state={{ from: "/dashboard/credits" }}
                className="text-primary underline-offset-2 hover:underline"
              >
                Sign in
              </Link>{" "}
              to see your balance, buy credits and get your referral link.
            </p>
          </div>
        </div>
      )}

      {balance.isError && (
        <div role="alert" className="flex items-start gap-3 rounded-lg border border-foreground/10 bg-card p-4">
          <Info className="mt-0.5 h-4 w-4 shrink-0 text-primary" />
          <div className="text-sm">
            <p className="font-medium">Couldn't load your credit balance</p>
            <p className="mt-1 text-muted-foreground">
              Try again in a moment. Self-hosted inference with{" "}
              <code className="rounded bg-muted px-1 py-0.5 text-[11px]">openeye serve</code> doesn't use credits.
            </p>
          </div>
        </div>
      )}

      {/* Balance + stats row */}
      {!isDemo && !balance.isError && <CreditStats
        balance={balance}
        currentBalance={currentBalance}
        txStats={txStats}
        transactionsLoading={transactions.isLoading}
      />}

      {/* Referral link (hidden when the program is off or unreachable) */}
      {!isDemo && !balance.isError && <ReferralCard />}

      {/* Pricing tiers */}
      {!isDemo && <div>
        <h2 className="mb-3 text-lg font-medium">Buy Credits</h2>
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {tiers.data?.pricing_tiers?.map((tier) => (
            <PricingTierCard
              key={tier.id}
              tier={tier}
              onBuy={() => handleBuy(tier)}
              loading={checkout.isPending}
            />
          ))}
          {tiers.isLoading && (
            <p className="col-span-full text-sm text-muted-foreground">Loading tiers...</p>
          )}
          {tiers.isError && !balance.isError && (
            <p className="col-span-full text-sm text-destructive" role="alert">
              Failed to load pricing tiers. Please refresh the page.
            </p>
          )}
          {tiers.isSuccess && (tiers.data?.pricing_tiers?.length ?? 0) === 0 && (
            <p className="col-span-full text-sm text-muted-foreground">
              No credit packs are on sale right now. Self-hosted inference is free; for hosted calls,{" "}
              <Link to="/contact" className="text-primary hover:underline">contact us</Link>.
            </p>
          )}
          {tiers.isError && balance.isError && (
            <p className="col-span-full text-sm text-muted-foreground">Credit packs couldn't be loaded. Refresh to try again.</p>
          )}
        </div>
      </div>}

      {/* Credit costs reference */}
      <div>
        <h2 className="mb-3 text-lg font-medium">Credit Costs per API Call</h2>
        <Card>
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Endpoint</TableHead>
                <TableHead>Model</TableHead>
                <TableHead className="text-right">Credits</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {creditCosts.map((cost) => (
                <TableRow key={cost.endpoint}>
                  <TableCell className="text-xs font-mono">{cost.endpoint}</TableCell>
                  <TableCell className="text-xs">
                    {cost.model}
                    <span className="block text-[11px] text-muted-foreground">{cost.status}</span>
                  </TableCell>
                  <TableCell className="text-right">
                    <Badge variant="secondary" className="tabular-nums">
                      {cost.credits}
                    </Badge>
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
          <div className="flex items-start gap-2 border-t px-4 py-3">
            <Info className="mt-0.5 h-3.5 w-3.5 shrink-0 text-muted-foreground" />
            <p className="text-xs text-muted-foreground">
              Self-hosted inference via{" "}
              <code className="rounded bg-muted px-1 py-0.5 text-[11px]">openeye serve</code>{" "}
              is always free and uses no credits. Failed calls are refunded and never charged.
            </p>
          </div>
        </Card>
      </div>

      {/* Transaction history */}
      {!isDemo && <TransactionHistory
        transactions={transactions}
        txPage={txPage}
        setTxPage={setTxPage}
      />}
    </div>
  );
}
