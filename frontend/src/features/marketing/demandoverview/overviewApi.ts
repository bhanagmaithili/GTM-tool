import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { apiFetch } from "@/shared/api/http";

/** The Overview routes (gtm/modules/demand_overview/api.py), hand-typed until the generated client is regenerated. Money arrives as decimal strings. */
const BASE = "/api/v2/demand-overview";
const json = { "Content-Type": "application/json" };

export type Days = 7 | 30 | 90;
export type Metric = "leads" | "mqls" | "sqls";
export interface Slice { channel: string; group: string; count: number; pct: number; members: { channel: string; count: number }[] }
export interface ChannelRow {
  group: string;
  channel: string;
  leads: number;
  mqls: number;
  sqls: number;
  opportunities: number;
  closed_won: number;
  pipeline_usd: string;
  won_usd: string;
  spend: string | null;
  budget: string | null;
  cost_per_lead: string | null;
  cost_per_mql: string | null;
  cost_per_sql: string | null;
}
export interface Overview {
  period: { start: string; end: string; days: number };
  funnel: { leads: number; mqls: number; sqls: number; opportunities: number; closed_won: number; mql_accounts: number; pipeline_usd: string };
  targets: { fiscal_year: string; mqls: number; pipeline_usd: number; closed_won: number };
  fiscal_year: { mqls: number; pipeline_usd: string; closed_won: number; since: string };
  split: Record<Metric, Slice[]>;
  bands: { key: string; label: string; count: number }[];
  groups: { group: string; rows: ChannelRow[]; subtotal: Omit<ChannelRow, "group" | "channel" | "budget" | "cost_per_lead" | "cost_per_sql"> }[];
  spend: { total: string | null; cost_per_mql: string | null; left_out_currencies: string[]; source: string; as_of: string | null };
  handoff: { lead_id: string; name: string; company: string | null; channel: string | null; band: "hot" | "ready_for_sdr"; pushed: boolean; combined: number | null; since: string | null; assigned: boolean }[];
  alerts: { key: string; title: string; count: number; to: string }[];
}

export function useOverview(days: Days, band: "hot" | "ready_for_sdr" | null) {
  return useQuery({ queryKey: ["demand-overview", days, band], queryFn: () => apiFetch<Overview>(`${BASE}?days=${days}${band ? `&band=${band}` : ""}`, { method: "GET" }), staleTime: 60_000 });
}

export function useSaveTargets() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: { fiscal_year: string; mqls: number; pipeline_usd: number; closed_won: number }) => apiFetch(`${BASE}/targets`, { method: "PUT", body: JSON.stringify(body), headers: json }),
    onSuccess: () => client.invalidateQueries({ queryKey: ["demand-overview"] }),
  });
}

export interface PlatformNumbers { impressions: number; clicks: number; spend: string; ctr: string | null; cpc: string | null; conversions: string; conversion_rate: string | null; cost_per_conversion: string | null }
export interface CrmNumbers { leads: number; lead_rate: string | null; cost_per_lead: string | null; mqls: number; cost_per_mql: string | null; sqls: number; opportunities: number; closed_won: number; pipeline_usd: string; won_usd: string }
export interface AdGroup { name: string | null; platform: PlatformNumbers; ads: { name: string; platform: PlatformNumbers }[] }
export interface Campaign { channel: string; campaign: string; campaign_id: string | null; platform: PlatformNumbers; crm: CrmNumbers; matched: boolean; ad_groups: AdGroup[] }
export interface Unmatched { channel: string; utm_campaign: string | null; has_export: boolean; leads: number; mqls: number; sqls: number; opportunities: number; closed_won: number; pipeline_usd: string }
export interface Campaigns {
  period: { start: string; end: string; days: number };
  campaigns: Campaign[];
  unmatched: Unmatched[];
  left_out_currencies: string[];
  as_of: string | null;
  totals: { platform: PlatformNumbers; matched_leads: number; unmatched_leads: number };
}

export function useCampaigns(days: Days) {
  return useQuery({ queryKey: ["demand-overview", "campaigns", days], queryFn: () => apiFetch<Campaigns>(`${BASE}/campaigns?days=${days}`, { method: "GET" }), staleTime: 60_000 });
}
