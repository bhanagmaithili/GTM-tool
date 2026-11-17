import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { apiFetch } from "@/shared/api/http";

// TODO: hand-typed against gtm/modules/marketing_briefs (campaign_schemas.py, ads_schemas.py, ads_api.py) until Build regenerates the orval client; then swap these for the generated hooks and types.
export interface Person {
  id: string;
  name: string;
}
export interface Campaign {
  id: string;
  name: string;
  campaign_key: string;
  goal: string | null;
  budget_cap: string | number | null;
  currency: string;
  starts_on: string | null;
  ends_on: string | null;
  status: string;
  program: string | null;
  audience_source: string | null;
  audience_rule: string | null;
  audience_size: number | null;
  ad_platform: string | null;
  ad_account_id: string | null;
  ad_external_id: string | null;
  ad_status: string | null;
  ad_status_at: string | null;
  ad_copy: number;
  ad_copy_approved: number;
  created_at: string;
}
export interface CampaignPiece {
  piece_id: string;
  title: string;
  status: string;
  owner: Person | null;
  chain_step: number;
}
export interface CampaignPieces {
  items: CampaignPiece[];
  all_approved: boolean;
}
export interface AdAction {
  id: string;
  kind: "create_draft" | "budget_cap";
  campaign_id: string;
  new_cap: string | number | null;
  state: "requested" | "done" | "failed" | "cancelled";
  requested_by: Person | null;
  confirmed_by: Person | null;
  confirmed_at: string | null;
  note: string | null;
  created_at: string;
}
export interface AdSwitches {
  create_draft: boolean;
  budget_write: boolean;
  p5_campaign_cap?: number;
}

const BASE = "/api/v2/marketing";
const KEY = ["marketing", "campaigns"] as const;

export const useCampaigns = () => useQuery({ queryKey: KEY, queryFn: () => apiFetch<{ items: Campaign[] }>(`${BASE}/campaigns`), staleTime: 30_000 });
export const useCampaign = (id: string) => useQuery({ queryKey: [...KEY, id], queryFn: () => apiFetch<Campaign>(`${BASE}/campaigns/${id}`) });
export const useCampaignPieces = (id: string) => useQuery({ queryKey: [...KEY, id, "ad-copy"], queryFn: () => apiFetch<CampaignPieces>(`${BASE}/campaigns/${id}/ad-copy`) });
export const useAdActions = (id: string) => useQuery({ queryKey: [...KEY, id, "ad-actions"], queryFn: () => apiFetch<{ items: AdAction[] }>(`${BASE}/campaigns/${id}/ad-actions`) });
export const useAdSwitches = () => useQuery({ queryKey: ["marketing", "ad-switches"], queryFn: () => apiFetch<AdSwitches>(`${BASE}/ad-switches`), staleTime: 60_000 });

function useAdPost<T>(path: (id: string) => string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => apiFetch<T>(path(id), { method: "POST" }),
    onSuccess: () => void client.invalidateQueries({ queryKey: KEY }),
  });
}
export const useRefreshAdStatus = () => useAdPost((id) => `${BASE}/campaigns/${id}/ad-status/refresh`);
export const useCreateAdDraft = () => useAdPost((id) => `${BASE}/campaigns/${id}/ad-draft`);
export const useConfirmAdAction = () => useAdPost((id) => `${BASE}/ad-actions/${id}/confirm`);
export const useCancelAdAction = () => useAdPost((id) => `${BASE}/ad-actions/${id}/cancel`);
