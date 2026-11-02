import type { TagColor } from "@/shared/ui";

// One colour per value, everywhere an account appears: lists, record, filters.
const TIER: Record<string, TagColor> = { hot: "orange", warm: "amber", monitor: "blue", cold: "gray" };

const STATUS: Record<string, TagColor> = {
  cold: "gray",
  in_progress: "blue",
  meeting_booked: "purple",
  meeting_done: "teal",
  in_pipeline: "green",
  not_a_fit: "red",
  dnd: "red",
  reach_out_later: "amber",
  customer: "green",
};

const DISPOSITION: Record<string, TagColor> = {
  working: "blue",
  interested: "green",
  nurture: "teal",
  not_interested: "gray",
  bad_fit: "red",
  do_not_target: "red",
};

const LANE: Record<string, TagColor> = {
  warm_intro: "pink",
  event_follow_up: "purple",
  cold_operator: "gray",
  cold_strategic: "blue",
};

// The research's verdict (or the imported file's).
const VERDICT: Record<string, TagColor> = { target: "green", watch: "amber", exclude: "gray" };

// Intent 1's score: 6 or more is high intent.
export const agentIntentColor = (score: number): TagColor => (score >= 6 ? "red" : "blue");

// Recotap's read of buying intent.
const INTENT: Record<string, TagColor> = { hot: "red", warm: "amber", cold: "blue" };
export const INTENT_LABELS: Record<string, string> = { hot: "Hot", warm: "Warm", cold: "Cold" };

const pick = (map: Record<string, TagColor>) => (value: string | null | undefined): TagColor =>
  (value && map[value]) || "gray";

export const tierColor = pick(TIER);
export const statusColor = pick(STATUS);
export const dispositionColor = pick(DISPOSITION);
export const laneColor = pick(LANE);
export const intentColor = pick(INTENT);
export const verdictColor = pick(VERDICT);

export const PARKED_STATUSES = new Set(["not_a_fit", "dnd"]);
/** What a person decides. Every other status is worked out from deals, meetings and touches, so nobody picks it. */
export const DECISION_STATUSES = new Set(["cold", "not_a_fit", "dnd", "reach_out_later"]);
export const REASON_REQUIRED_STATUSES = new Set(["not_a_fit", "reach_out_later", "dnd"]);
export const REASON_MIN_LENGTH = 5;

export function labelFor(options: { value: string; label: string }[] | undefined, value: string | null | undefined) {
  if (!value) return null;
  return options?.find((option) => option.value === value)?.label ?? value;
}

/** Options with the colour dot their tag shows in lists. */
export function coloured(options: { value: string; label: string }[] | undefined, colour: (value: string) => TagColor) {
  return (options ?? []).map((option) => ({ ...option, color: colour(option.value) }));
}
