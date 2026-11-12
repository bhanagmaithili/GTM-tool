import type { Milestone } from "@/shared/api/legacyDashboard";
import { formatNumber } from "@/shared/lib/format";

/** The stage milestones, as Sales Analytics has always named them, with what each one counts. */
export const MILESTONE_INFO: Record<Milestone, { label: string; hint: string }> = {
  demo_scheduled: { label: "Demo scheduled", hint: "Companies whose first meeting (discovery or demo) was first scheduled in the period. Each company counts once." },
  demo_done: { label: "Demo done", hint: "Companies whose first meeting (discovery or demo) first happened in the period." },
  qualified_lead: { label: "Qualified", hint: "Companies that first became a qualified lead in the period." },
  poc_agreed: { label: "POC agreed", hint: "Companies that first agreed to a POC in the period." },
  poc_wip: { label: "POC WIP", hint: "Companies whose POC first got under way in the period." },
  poc_done: { label: "POC done", hint: "Companies that first finished a POC in the period." },
  commercial_negotiation: { label: "Commercial negotiation", hint: "Companies that first reached commercial negotiation in the period." },
  workshop_msa: { label: "Workshop / MSA", hint: "Companies that first reached a workshop or MSA review in the period." },
  closed_won: { label: "Closed won", hint: "Deals won in the period; the won value is the sum of their amounts." },
};

/** The milestones in three phases, so a dozen tiles read as one journey. */
export const PHASES: { title: string; milestones: Milestone[] }[] = [
  { title: "Demos", milestones: ["demo_scheduled", "demo_done", "qualified_lead"] },
  { title: "Proof of concept", milestones: ["poc_agreed", "poc_wip", "poc_done"] },
  { title: "Closing", milestones: ["commercial_negotiation", "workshop_msa", "closed_won"] },
];

export const DEMO_MILESTONES: Milestone[] = ["demo_scheduled", "demo_done"];

export type MeetingBucket = "next_1w" | "next_2w" | "beyond_2w" | "direct_sql" | "demo_rescheduled";

/** The demos booked in the period, by when they happen and who they're with. */
export const MEETING_BUCKETS: {
  key: MeetingBucket;
  total: "meetings_next_1w" | "meetings_next_2w" | "meetings_beyond_2w" | "direct_sql" | "demo_rescheduled";
  label: string;
  hint: string;
}[] = [
  { key: "next_1w", total: "meetings_next_1w", label: "Held or within a week", hint: "Demos booked in the period whose meeting has already happened or is less than 7 days away." },
  { key: "next_2w", total: "meetings_next_2w", label: "In 1–2 weeks", hint: "Demos booked in the period whose meeting is 7 to 14 days away." },
  { key: "beyond_2w", total: "meetings_beyond_2w", label: "Later or no date", hint: "Demos booked in the period more than two weeks out, or with no meeting on the calendar yet." },
  {
    key: "direct_sql",
    total: "direct_sql",
    label: "Direct SQL",
    hint: "Demos booked in the period with a VP, SVP or Head/Chief. The Incentives board counts a Direct SQL once that demo is done.",
  },
  { key: "demo_rescheduled", total: "demo_rescheduled", label: "Rescheduled", hint: "Deals whose demo date moved in the period while still in Demo scheduled." },
];

export const MONTHLY_SERIES = [
  { key: "demo_done", label: "Demos done" },
  { key: "poc_agreed", label: "POCs agreed" },
  { key: "poc_wip", label: "POCs started" },
  { key: "poc_done", label: "POCs done" },
  { key: "closed_won", label: "Closed won" },
] as const;

/** The deal's MEDDPICC forecast category, as the deal page names it. */
export const FORECAST_LABELS: Record<string, string> = { commit: "Commit", best_case: "Best case", pipeline: "Pipeline" };

const ACRONYMS = /\b(poc|msa|wip|sql|ae|sdr|mql|tofu|mofu|bofu)\b/gi;

/** Stage names as people read them: "DEMO DONE" (configured in capitals) shows as "Demo done"; "POC" stays "POC". */
export function stageLabel(label: string | null | undefined): string {
  if (!label) return "—";
  if (label !== label.toUpperCase()) return label;
  return (label.charAt(0) + label.slice(1).toLowerCase()).replace(ACRONYMS, (word) => word.toUpperCase());
}

const CAPS_RUN = /\b[A-Z][A-Z/&-]*(?:[\s/-]+[A-Z][A-Z/&-]*)*\b/g;

/** Stage names inside a sentence, e.g. "DEMO DONE → QUALIFIED LEAD", read like stageLabel's. */
export function tidyCaps(text: string): string {
  return text.replace(CAPS_RUN, (run) => (run.length > 1 ? stageLabel(run) : run));
}

/** The classic API sends UTC times without a zone; read them as UTC rather than local time. */
export function utc(value: string): string {
  return /(?:[zZ]|[+-]\d{2}:?\d{2})$/.test(value) ? value : `${value}Z`;
}

/** "1 deal", "12 deals". */
export function deals(count: number): string {
  return `${formatNumber(count)} deal${count === 1 ? "" : "s"}`;
}

/** "3 of 7 (43%)", with the counts first so a small sample is obvious. */
export function rateText(rate: { hits: number; of: number; pct: number | null } | null | undefined): string {
  if (!rate || !rate.of) return "—";
  return `${rate.pct ?? 0}% (${rate.hits} of ${rate.of})`;
}
