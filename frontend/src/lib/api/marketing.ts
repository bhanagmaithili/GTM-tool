import { request } from "./core";

export type MarketingFunnelStep = {
  key: "added" | "assigned" | "demo_scheduled" | "demo_done" | "closed_won";
  label: string;
  count: number;
  pct_of_previous: number | null;
  pct_of_added: number | null;
};

export type MarketingChannelRow = {
  channel: string;
  /** Raw stored value ("" = unspecified), used to drill into a row. */
  channel_key: string;
  added: number;
  assigned: number;
  demo_scheduled: number;
  demo_done: number;
  closed_won: number;
  added_to_demo_pct: number | null;
};

export type MarketingAgingRow = {
  id: string;
  name: string;
  channel: string | null;
  added_at: string;
  days_waiting: number;
  sdr_name: string | null;
  ae_name: string | null;
};

export type MarketingFunnel = {
  days: number;
  steps: MarketingFunnelStep[];
  prospects_added: number;
  channels: MarketingChannelRow[];
  aging: MarketingAgingRow[];
};

export type MarketingFunnelAccount = {
  id: string;
  name: string;
  channel: string | null;
  added_at: string;
  sdr_name: string | null;
  ae_name: string | null;
};

export type MarketingOverallTile = { key: string; label: string; count: number };
export type MarketingOverall = { days: number; tiles: MarketingOverallTile[]; won_value: number };
export type MarketingOverallDeal = {
  deal_id: string;
  deal_name: string;
  account: string | null;
  ae_name: string | null;
  sdr_name: string | null;
  reached_on: string;
  meeting_date: string | null;
  meeting_booked_with: string | null;
  value: number | null;
  events: string[];
};

export type ProspectWithAccountInput = {
  account_name: string;
  website: string;
  marketing_channel?: string;
  first_name?: string;
  last_name?: string;
  email?: string;
  phone?: string;
  title?: string;
  linkedin_url?: string;
  additional_phones?: { number: string; label?: string }[];
  additional_notes?: string;
};

export const marketingApi = {
  /** Marketing Inbound: add a prospect and create its (not-yet-in-the-CRM) account in one go. */
  addProspectWithAccount: (data: ProspectWithAccountInput) =>
    request<unknown>("/api/v1/marketing/prospects/with-account", { method: "POST", body: JSON.stringify(data) }),
  overall: (days: number) => request<MarketingOverall>(`/api/v1/marketing/overall?days=${days}`),
  overallDeals: (milestone: string, days: number) =>
    request<MarketingOverallDeal[]>(`/api/v1/marketing/overall/deals?milestone=${encodeURIComponent(milestone)}&days=${days}`),
  funnel: (days: number) => request<MarketingFunnel>(`/api/v1/marketing/funnel?days=${days}`),
  funnelAccounts: (step: MarketingFunnelStep["key"], days: number, channel?: string) =>
    request<MarketingFunnelAccount[]>(
      `/api/v1/marketing/funnel/accounts?step=${step}&days=${days}${channel !== undefined ? `&channel=${encodeURIComponent(channel)}` : ""}`,
    ),
};

export type EventMoveOption = { event: string; accounts: number; prospects: number };
export type EventMoveOptions = { events: EventMoveOption[]; moved_accounts: number; moved_prospects: number };
export type EventMoveResult = { dry_run: boolean; accounts: number; prospects: number; accounts_with_deals: number };

export const marketingEventMoveApi = {
  options: () => request<EventMoveOptions>("/api/v1/marketing/event-move/options"),
  move: (events: string[], dryRun: boolean) =>
    request<EventMoveResult>("/api/v1/marketing/event-move", {
      method: "POST",
      body: JSON.stringify({ events, dry_run: dryRun }),
    }),
  undo: () => request<{ accounts: number; prospects: number }>("/api/v1/marketing/event-move/undo", { method: "POST" }),
};
