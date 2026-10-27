import type { OutcomeRow } from "@/shared/api/generated/model";
import type { RepActivity } from "@/shared/api/legacyDashboard";
import type { ActivityMetric } from "@/shared/api/legacyDrilldowns";
import { compactMoney, SMALL_BASE } from "./charts/delta";
import { deals } from "./labels";

/** One scorecard column: what it counts, how it shows, and the records behind it. */
export interface ScoreColumn {
  key: string;
  label: string;
  hint: string;
  value: (row: RepActivity) => number | null;
  /** Whole numbers unless given. */
  format?: (value: number) => string;
  /** A second line, e.g. "42% connected". */
  sub?: (row: RepActivity) => string;
  /** The previous period's value, for the change badge. */
  prev?: (row: RepActivity) => number;
  /** Grey the value: too few cases to lean on. */
  muted?: (row: RepActivity) => boolean;
  /** Rates and medians don't add up across reps. */
  noTotal?: boolean;
  /** The records behind it: an activity list… */
  metric?: ActivityMetric;
  /** …or something else to open. */
  open?: (row: RepActivity) => void;
}

const share = (part: number, whole: number, what: string) => (whole ? `${Math.round((part / whole) * 100)}% ${what}` : "");

const TOUCHES: ScoreColumn = {
  key: "total",
  label: "Touches",
  hint: "Calls, emails sent and LinkedIn touches in the period.",
  value: (r) => r.total,
  prev: (r) => r.prev_total,
  metric: "total",
};

const MEETINGS: ScoreColumn = {
  key: "meetings",
  label: "Meetings",
  hint: "Meetings with prospects from the calendar, tl;dv or logged by hand. Cancelled ones are left out; no-shows still count.",
  value: (r) => r.meetings,
  prev: (r) => r.prev_meetings,
  metric: "meetings",
};

export const SDR_COLUMNS: ScoreColumn[] = [
  TOUCHES,
  {
    key: "calls",
    label: "Calls",
    hint: "Calls made, one per call; calls on deals past Demo done don't count. Aircall calls count for the deal's or contact's owner.",
    value: (r) => r.calls,
    sub: (r) => share(r.connected_calls, r.calls, "connected"),
    prev: (r) => r.prev_calls,
    metric: "calls",
  },
  {
    key: "emails",
    label: "Emails",
    hint: "Emails sent, manual and Instantly, each message once. The share is replies received per email sent.",
    value: (r) => r.emails,
    sub: (r) => share(r.email_replies, r.emails, "replied"),
    prev: (r) => r.prev_emails,
    metric: "emails",
  },
  {
    key: "linkedin",
    label: "LinkedIn",
    hint: "LinkedIn touches logged.",
    value: (r) => r.linkedin_reachouts,
    prev: (r) => r.prev_linkedin_reachouts,
    metric: "linkedin_reachouts",
  },
  MEETINGS,
  {
    key: "demos_scheduled",
    label: "Demos booked",
    hint: "Deals this SDR sourced that reached Demo scheduled in the period.",
    value: (r) => r.demos_scheduled,
    metric: "demos_scheduled",
  },
  { key: "demos_done", label: "Demos done", hint: "Deals this SDR sourced that reached Demo done in the period.", value: (r) => r.demos_done, metric: "demos_done" },
  {
    key: "demos_converted",
    label: "Qualified",
    hint: "Deals this SDR sourced that reached Qualified in the period. The share compares with the period's demos done, which aren't always the same deals.",
    value: (r) => r.demos_converted,
    sub: (r) => share(r.demos_converted, r.demos_done, "of demos done"),
    metric: "demos_converted",
  },
];

/** The AE board adds what they close: open pipeline now, and the period's wins, win rate and cycle. */
export function aeColumns(outcome: (row: RepActivity) => OutcomeRow | undefined, openPipeline: (row: RepActivity) => void): ScoreColumn[] {
  return [
    TOUCHES,
    MEETINGS,
    {
      key: "ae_demos_scheduled",
      label: "Demos booked",
      hint: "Deals this AE owns that reached Demo scheduled in the period.",
      value: (r) => r.ae_demos_scheduled,
      metric: "ae_demos_scheduled",
    },
    { key: "ae_demos_done", label: "Demos done", hint: "Deals this AE owns that reached Demo done in the period.", value: (r) => r.ae_demos_done, metric: "ae_demos_done" },
    {
      key: "ae_demos_converted",
      label: "Qualified",
      hint: "Deals this AE owns that reached Qualified in the period.",
      value: (r) => r.ae_demos_converted,
      sub: (r) => share(r.ae_demos_converted, r.ae_demos_done, "of demos done"),
      metric: "ae_demos_converted",
    },
    {
      key: "pipeline",
      label: "Open pipeline",
      hint: "Open deals this AE owns right now.",
      value: (r) => r.pipeline_amount,
      format: compactMoney,
      sub: (r) => (r.active_deals ? deals(r.active_deals) : ""),
      open: openPipeline,
    },
    {
      key: "won",
      label: "Won",
      hint: "Deals this AE won in the period.",
      value: (r) => outcome(r)?.won_value ?? 0,
      format: compactMoney,
      sub: (r) => (outcome(r)?.won ? deals(outcome(r)?.won ?? 0) : ""),
    },
    {
      key: "win_rate",
      label: "Win rate",
      hint: "Won ÷ (won + lost) of this AE's deals that ended in the period. Grey: fewer than ten ended.",
      value: (r) => outcome(r)?.win_rate.pct ?? null,
      format: (value) => `${Math.round(value)}%`,
      sub: (r) => (outcome(r)?.win_rate.of ? `${outcome(r)?.win_rate.hits} of ${outcome(r)?.win_rate.of}` : ""),
      muted: (r) => (outcome(r)?.win_rate.of ?? 0) < SMALL_BASE,
      noTotal: true,
    },
    {
      key: "cycle",
      label: "Cycle",
      hint: "Median days from creation to win, for this AE's wins in the period.",
      value: (r) => outcome(r)?.cycle_median_days ?? null,
      format: (value) => `${Math.round(value)}d`,
      noTotal: true,
    },
  ];
}
