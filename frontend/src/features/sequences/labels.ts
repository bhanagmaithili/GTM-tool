import type { TagColor } from "@/shared/ui";

/** Tag colours for the statuses the API labels (gtm.modules.sequences.vocabulary). */
export const SEQUENCE_COLOR: Record<string, TagColor> = { draft: "gray", active: "green", paused: "amber", archived: "gray" };
export const ENROLLMENT_COLOR: Record<string, TagColor> = { active: "blue", paused: "amber", completed: "green", stopped: "gray", removed: "gray" };
/** Someone who hasn't started for a reason other than room (the row's waiting_note says which): "Waiting for room" only ever means room. */
export const NOT_STARTED = "Not started";
/** What a person's status reads as, and its colour: the API's label, except for someone held back from starting by something other than room. */
export const enrollmentTag = (row: { status: string; status_label: string; waiting_note?: string | null }): { label: string; color: TagColor } =>
  row.status === "queued" && row.waiting_note ? { label: NOT_STARTED, color: "amber" } : { label: row.status_label, color: ENROLLMENT_COLOR[row.status] ?? "gray" };
export const RUN_COLOR: Record<string, TagColor> = {
  planned: "gray",
  scheduled: "gray",
  waiting: "blue",
  queued: "blue",
  sending: "blue",
  attention: "amber",
  sent: "green",
  done: "green",
  skipped: "gray",
  failed: "red",
  bounced: "red",
  cancelled: "gray",
};

export const REPLY_TONES = [
  { value: "positive", label: "Positive", color: "green" },
  { value: "neutral", label: "Neutral", color: "gray" },
  { value: "negative", label: "Not interested", color: "red" },
] as const satisfies { value: string; label: string; color: TagColor }[];

export type ReplyTone = (typeof REPLY_TONES)[number]["value"];

export const toneOf = (tone: string | null | undefined) => REPLY_TONES.find((t) => t.value === tone) ?? null;

/** "1 person", "3 people". */
export const people = (count: number) => `${count} ${count === 1 ? "person" : "people"}`;
