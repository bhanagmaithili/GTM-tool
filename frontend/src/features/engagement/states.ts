import type { EngagementBrief, EngagementThresholds, EngagementTouch } from "@/shared/api/generated/model";
import { formatRelative } from "@/shared/lib/format";
import type { TagColor } from "@/shared/ui";

export type EngagementState = EngagementBrief["state"];

/** Every state, the most pressing first: the board's filter, the chips and the legend read this one list. */
export const ENGAGEMENT_STATES: { value: EngagementState; label: string; color: TagColor; hint: string; action: string }[] = [
  { value: "waiting_on_us", label: "Waiting on us", color: "orange", hint: "They reached out and nobody on our side has answered", action: "Answer them" },
  { value: "engaged", label: "Engaged", color: "green", hint: "They've responded recently, or a meeting is booked", action: "Keep going" },
  { value: "cooling", label: "Cooling", color: "amber", hint: "They've responded before, but not lately", action: "Give them a reason to re-engage" },
  { value: "chasing", label: "Chasing", color: "blue", hint: "We're reaching out and they haven't responded", action: "Change the approach or the person" },
  { value: "gone_quiet", label: "Gone quiet", color: "red", hint: "Nothing from either side for a while", action: "Revive it or close it" },
  { value: "not_started", label: "Not started", color: "gray", hint: "No touches yet on either side", action: "Start" },
];

const BY_STATE = Object.fromEntries(ENGAGEMENT_STATES.map((state) => [state.value, state])) as Record<EngagementState, (typeof ENGAGEMENT_STATES)[number]>;

export function stateTone(state: EngagementState) {
  return BY_STATE[state] ?? BY_STATE.not_started;
}

/** What each state means with this workspace's numbers (Settings → Pipeline). */
export function stateRules(t: EngagementThresholds): string[] {
  return [
    `Waiting on us: they reached out and nobody on our side has for ${t.reply_hours} hours or more.`,
    `Engaged: they responded in the last ${t.engaged_days} days, or a meeting is booked.`,
    `Cooling: their last response was ${t.engaged_days + 1}–${t.cooling_days} days ago.`,
    `Chasing: they haven't responded in ${t.cooling_days} days (or ever), and we've reached out in the last ${t.rep_days}.`,
    "Gone quiet: nothing from either side in that time.",
  ];
}

/** "Email from them · Ana Ruiz · 2 days ago" */
export function touchLine(touch: EngagementTouch, now: Date): string {
  return [touch.label, touch.who, formatRelative(touch.at, now)].filter(Boolean).join(" · ");
}
