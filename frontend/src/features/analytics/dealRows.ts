import type { DealLine, ForecastDeal, RiskDeal } from "@/shared/api/generated/model";
import type { MilestoneDeal } from "@/shared/api/legacyDashboard";
import type { BookedFromDeal, BucketDeal, OpenDeal } from "@/shared/api/legacyDrilldowns";
import type { BucketedDeal, IncentiveDeal, PerformanceDeal } from "@/shared/api/legacyPerformance";
import { FORECAST_LABELS, stageLabel, tidyCaps } from "./labels";

/** One deal as every analytics drill-down shows it; each source's rows are mapped into this. */
export interface DealRow {
  id: string;
  name: string;
  account?: string | null;
  ae?: string | null;
  sdr?: string | null;
  stage?: string | null;
  amount?: number | null;
  currency?: string;
  daysInStage?: number | null;
  closeDate?: string | null;
  reachedOn?: string | null;
  meetingDate?: string | null;
  meetingWith?: string | null;
  move?: string | null;
  /** Why it's on the list: the risk rule, what changed, … (the drill names the column). */
  note?: string | null;
  /** The forecast category, and whether the AE committed. */
  category?: string | null;
  geography?: string | null;
  source?: string | null;
  events?: string[];
  mql?: boolean;
}

const DAY = 86_400_000;

export const fromMilestone = (d: MilestoneDeal): DealRow => ({
  id: d.deal_id ?? "",
  name: d.deal_name,
  account: d.company_name,
  ae: d.assigned_ae,
  sdr: d.assigned_sdr,
  amount: d.deal_value,
  reachedOn: d.reached_at,
  meetingDate: d.close_date_est,
  meetingWith: d.meeting_booked_with,
  events: d.events,
  mql: d.is_marketing_lead,
});

export const fromBucket = (d: BucketDeal): DealRow => ({
  id: d.deal_id,
  name: d.deal_name,
  ae: d.ae_name || null,
  sdr: d.sdr_name || null,
  meetingDate: d.date_of_meeting,
  meetingWith: d.meeting_booked_with,
  events: d.events,
  mql: d.is_marketing_lead,
});

/** `label` turns a stage id into the workspace's name for it. */
export const fromPerformance =
  (label: (stage: string | null) => string, now = Date.now()) =>
  (d: PerformanceDeal): DealRow => ({
    id: d.deal_id,
    name: d.deal_name,
    ae: d.ae_name,
    sdr: d.sdr_name,
    amount: d.amount,
    stage: d.stage ? label(d.stage) : null,
    daysInStage: d.stage_entered_at ? Math.max(0, Math.floor((now - new Date(`${d.stage_entered_at.replace(/Z?$/, "Z")}`).getTime()) / DAY)) : null,
    closeDate: d.close_date,
    move: d.move_from_stage && d.move_to_stage ? `${label(d.move_from_stage)} → ${label(d.move_to_stage)}` : null,
  });

export const fromLine = (d: DealLine): DealRow => ({
  id: d.id,
  name: d.name,
  account: d.account,
  ae: d.owner,
  sdr: d.sdr,
  amount: d.value,
  currency: d.currency,
  stage: stageLabel(d.stage_label),
  meetingDate: d.close_date,
  note: d.detail ? tidyCaps(d.detail) : null,
});

export const fromRisk = (d: RiskDeal): DealRow => ({
  id: d.id,
  name: d.name,
  account: d.account,
  ae: d.owner?.name,
  sdr: d.sdr?.name,
  amount: d.value,
  currency: d.currency,
  stage: stageLabel(d.stage_label),
  daysInStage: d.days_in_stage,
  meetingDate: d.close_date,
  note: d.reasons.map((r) => r.label).join(" · "),
});

export const fromForecast = (d: ForecastDeal): DealRow => ({
  id: d.id,
  name: d.name,
  account: d.account,
  ae: d.owner?.name,
  amount: d.value,
  currency: d.currency,
  stage: stageLabel(d.stage_label),
  closeDate: d.close_date,
  category: `${FORECAST_LABELS[d.category]}${d.committed ? " · AE committed" : ""}`,
});

export const fromBucketed = (d: BucketedDeal): DealRow => ({ id: d.deal_id, name: d.deal_name, ae: d.ae_name, amount: d.amount, stage: stageLabel(d.stage) });

export const fromOpenDeal = (d: OpenDeal): DealRow => ({ id: d.deal_id, name: d.deal_name, ae: d.ae_name, amount: d.deal_value, stage: stageLabel(d.stage_label) });

export const fromBookedFrom = (d: BookedFromDeal): DealRow => ({
  id: d.deal_id,
  name: d.deal_name,
  ae: d.ae_name,
  sdr: d.sdr_name,
  meetingWith: d.meeting_booked_with,
  source: d.meeting_booked_from,
});

export const fromIncentive =
  (label: (stage: string | null) => string) =>
  (d: IncentiveDeal): DealRow => ({
    id: d.deal_id,
    name: d.deal_name,
    ae: d.ae_name || null,
    sdr: d.sdr_name || null,
    // A Direct SQL's date is its meeting; a Qualified SQL's is when it qualified.
    ...(d.source === "direct_sql" ? { meetingDate: d.date } : { reachedOn: d.date }),
    meetingWith: d.meeting_booked_with,
    source: d.deal_source,
    stage: d.current_stage ? label(d.current_stage) : null,
  });
