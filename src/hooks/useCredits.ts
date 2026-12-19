import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { useAuth } from "./useAuth";
import { credApi } from "@/lib/cred-api";
import { isCredSystemConfigured } from "@/lib/deployment-env";
import { toastMutationError } from "@/lib/utils";

/** The demo user has no session, so every /api/cred call would answer 401. */
function useHasCreditAccount() {
  const { user, isDemo } = useAuth();
  return !!user && !isDemo;
}

export function useCreditBalance() {
  const enabled = useHasCreditAccount();
  return useQuery({
    queryKey: ["credits", "balance"],
    queryFn: () => credApi.getBalance(),
    enabled,
    refetchInterval: 30_000,
    refetchIntervalInBackground: false,
  });
}



export function useCreateCheckout() {
  return useMutation({
    mutationFn: ({ tierId, successUrl, cancelUrl }: { tierId: string; successUrl: string; cancelUrl: string }) =>
      credApi.createCheckout(tierId, successUrl, cancelUrl),
    onError: (err) => toastMutationError("Checkout", err),
  });
}

export function usePricingTiers() {
  const enabled = useHasCreditAccount();
  return useQuery({
    queryKey: ["credits", "tiers"],
    queryFn: () => credApi.getPricingTiers(),
    enabled,
    staleTime: 5 * 60 * 1000,
  });
}

export function useCreditTransactions(page = 0, pageSize = 20) {
  const enabled = useHasCreditAccount();
  return useQuery({
    queryKey: ["credits", "transactions", page, pageSize],
    queryFn: () => credApi.getTransactions(page, pageSize),
    enabled,
  });
}

export function useSyncCredUser() {
  return useMutation({
    mutationFn: () => credApi.syncUser(),
    onError: (err) => toastMutationError("Credit account sync", err),
    retry: 3,
  });
}

export function useReferral() {
  const enabled = useHasCreditAccount();
  return useQuery({
    queryKey: ["credits", "referral"],
    queryFn: () => credApi.getReferral(),
    enabled,
    staleTime: 10 * 60 * 1000,
    retry: 1,
  });
}
