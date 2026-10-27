/**
 * Funnel, pipeline health, close-date forecast and the SDR incentive board
 * from the classic /api/v1/performance endpoints: the metric dictionary the
 * reports share (see legacyDashboard.ts). Non-admins get their own deals only;
 * the server enforces it.
 */
import { apiFetch } from "./http";

export type Period = "week" | "month" | "quarter";

function query(values: Record<string, string | number | boolean | undefined | null | string[]>): string {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(values)) {
    if (Array.isArray(value)) value.forEach((v) => params.append(key, v));
    else if (value !== undefined && value !== null && value !== "") params.set(key, String(value));
  }
  return params.toString();
}

/** A period the funnel reads: a calendar week/month/quarter, or the page's custom range. */
export interface FunnelPeriod {
  period: Period | "custom";
  customStart?: string;
  customEnd?: string;
  repId?: string;
}

const periodQuery = (p: FunnelPeriod) => ({ period: p.period, custom_start: p.customStart, custom_end: p.customEnd, rep_id: p.repId });

export interface ConversionRow {
  from_stage: string;
  to_stage: string;
  deals: number;
  conv_rate: number;
  median_days: number | null;
  is_overall: boolean;
}

export interface Funnel {
  period_label: string;
  period_start: string;
  period_end: string;
  funnel: { stage: string; deal_count: number; total_value: number }[];
  conversion: ConversionRow[];
  movement: Partial<Record<"advanced" | "regressed" | "exited" | "entered", number>>;
  spilled_pipeline: { stage: string; deals: number; total_value: number }[];
}

export function funnel(p: FunnelPeriod) {
  return apiFetch<Funnel>(`/api/v1/performance/funnel?${query(periodQuery(p))}`);
}

/** A deal as the performance drill-downs list it. */
export interface PerformanceDeal {
  deal_id: string;
  deal_name: string;
  amount: number | null;
  stage_entered_at: string | null;
  ae_name: string | null;
  sdr_name: string | null;
  stage: string | null;
  move_from_stage: string | null;
  move_to_stage: string | null;
  close_date: string | null;
}

export function transitionDeals(p: FunnelPeriod, row: Pick<ConversionRow, "from_stage" | "to_stage" | "is_overall">) {
  return apiFetch<PerformanceDeal[]>(
    `/api/v1/performance/funnel-transition-deals?${query({ ...periodQuery(p), from_stage: row.from_stage, to_stage: row.to_stage, is_overall: row.is_overall || undefined })}`,
  );
}

export function spilledDeals(p: FunnelPeriod, stage: string) {
  return apiFetch<PerformanceDeal[]>(`/api/v1/performance/spilled-pipeline-deals?${query({ ...periodQuery(p), stage })}`);
}

export interface DealHealth {
  total_stuck: number;
  red_alert_buckets: Record<string, number>;
  red_alert_deals: Record<string, PerformanceDeal[]>;
  /** Calendar days a deal may sit in each bucket's stage(s) before it's flagged. */
  red_alert_limits: Record<string, number>;
}

/** Deals past the red-alert time in stage; follows the rep filter only when exactly one rep is picked. */
export function dealHealth(repId?: string) {
  return apiFetch<DealHealth>(`/api/v1/performance/deal-health?${query({ rep_id: repId })}`);
}

/** The live open deals in one stage, for the page's geography and (from By Rep) chosen AEs. */
export function stageDeals(stage: string, repIds: string[], geo: string[]) {
  return apiFetch<PerformanceDeal[]>(`/api/v1/performance/pipeline-stage-deals?${query({ stage, rep_id: repIds, geography: geo })}`);
}

export interface BucketedDeal {
  deal_id: string;
  deal_name: string;
  amount: number | null;
  /** The stage's display label. */
  stage: string;
  ae_name: string | null;
}

export interface PipelineBuckets {
  low_value_late_stage_count: number;
  low_value_late_stage_deals: BucketedDeal[];
  small_avg_count: number;
  small_avg_deals: BucketedDeal[];
}

/** Always workspace-wide: late-stage deals under $750K and open deals of $100K or less. */
export function pipelineBuckets() {
  return apiFetch<PipelineBuckets>("/api/v1/performance/pipeline-buckets");
}

export type CloseDatePeriod = Period | "overall";

export interface CloseDateBucket {
  key: string;
  label: string;
  color: string | null;
  amount: number;
  deal_count: number;
}

export interface CloseDates {
  period_label: string;
  period_start: string | null;
  period_end: string | null;
  by_stage: CloseDateBucket[];
  by_rep: (CloseDateBucket & { stages: CloseDateBucket[] })[];
}

export function closeDates(period: CloseDatePeriod, repId?: string) {
  return apiFetch<CloseDates>(`/api/v1/performance/close-date-buckets?${query({ period, rep_id: repId })}`);
}

export function closeDateDeals(period: CloseDatePeriod, filter: { stage?: string; repId?: string }) {
  return apiFetch<PerformanceDeal[]>(`/api/v1/performance/close-date-deals?${query({ period, stage: filter.stage, rep_id: filter.repId })}`);
}

export interface IncentiveRow {
  sdr_id: string;
  sdr_name: string;
  direct_sql: number;
  converted: number;
  sql_total: number;
  target: number;
  attainment: number | null;
}

export interface Incentives {
  period_label: string;
  period_start: string;
  period_end: string;
  target: number;
  rows: IncentiveRow[];
}

export function incentives(period: Period, repIds: string[], anchor?: string) {
  return apiFetch<Incentives>(`/api/v1/performance/incentives?${query({ period, rep_id: repIds, anchor })}`);
}

export interface IncentiveDeal {
  deal_id: string;
  deal_name: string;
  ae_name: string;
  sdr_name: string;
  date: string | null;
  source: "direct_sql" | "converted";
  meeting_booked_with: string | null;
  deal_source: string | null;
  current_stage: string | null;
}

export function incentiveDeals(sdrId: string, period: Period, bucket: "direct_sql" | "converted", anchor?: string) {
  return apiFetch<{ sdr_name: string; period_label: string; rows: IncentiveDeal[] }>(`/api/v1/performance/incentives/deals?${query({ sdr_id: sdrId, period, bucket, anchor })}`);
}

/** Admins: one SDR's SQL target for a period; null puts them back on the workspace's base target. */
export function setIncentiveTarget(sdrId: string, period: Period, target: number | null) {
  return apiFetch<{ target: number; is_override: boolean }>(`/api/v1/performance/incentives/targets/${sdrId}`, { method: "PUT", body: JSON.stringify({ period, target }) });
}
