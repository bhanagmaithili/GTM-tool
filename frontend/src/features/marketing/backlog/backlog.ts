import type { TagColor } from "@/shared/ui";
import type { BacklogStatus, Counters } from "./backlogApi";

export const STATUS: Record<BacklogStatus, { label: string; color: TagColor }> = {
  suggested: { label: "Suggested", color: "blue" },
  accepted: { label: "Accepted", color: "green" },
  scheduled: { label: "Scheduled", color: "amber" },
  done: { label: "Done", color: "gray" },
  rejected: { label: "Rejected", color: "red" },
};

export const FILTERS = [
  { value: "suggested", label: "Suggested" },
  { value: "accepted", label: "Accepted" },
  { value: "scheduled", label: "Scheduled" },
  { value: "done", label: "Done" },
  { value: "rejected", label: "Rejected" },
] as const;

/** "5 of 8 suggestions accepted (63%)", or nothing to say yet. */
export function acceptedLine(c: Counters): string {
  const decided = c.ever_accepted + c.ever_rejected;
  if (!decided || c.accept_rate === null) return "No suggestion decided yet";
  return `${c.ever_accepted} of ${decided} suggestions accepted (${Math.round(c.accept_rate * 100)}%)`;
}

type Channel = import("./backlogApi").BacklogChannel;

/** The two counts the rail shows: ideas waiting for the owner, and ideas queued for the next runs. */
export const toReview = (c: Channel) => c.to_review ?? c.counters.suggested;
export const upNext = (c: Channel) => c.up_next ?? c.counters.accepted + c.counters.scheduled;

/** Channels grouped by motion, in the order the motions first appear. */
export function groupByMotion(channels: Channel[]): { motion: string; channels: Channel[] }[] {
  const groups = new Map<string, Channel[]>();
  for (const c of channels) groups.set(c.motion_name, [...(groups.get(c.motion_name) ?? []), c]);
  return [...groups].map(([motion, list]) => ({ motion, channels: list }));
}

/** One line for the Next run banner. Falls back to the counts while the API sends no next-run detail. */
export function nextRunLine(c: Channel): string {
  const run = c.next_run;
  const next = upNext(c);
  const by = run?.needs_theme_by ? new Date(run.needs_theme_by).toLocaleDateString(undefined, { day: "numeric", month: "short" }) : null;
  const head = run?.sequence_name ? `${run.sequence_name}${by ? ` needs a theme by ${by}` : ""}. ` : "";
  return `${head}${next > 0 ? "The top idea in Up next becomes the theme of the next run." : "Nothing is in Up next yet: accept an idea so the next run has a theme."}`;
}

export type IdeaTab = "review" | "next" | "used";
/** The tab names a link carries (?tab=to_review | up_next | used) and the tab each opens. */
export const TAB_OF_LINK: Record<string, IdeaTab> = { to_review: "review", up_next: "next", used: "used" };
