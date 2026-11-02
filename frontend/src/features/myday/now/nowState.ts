import { LIVE_MS } from "@/features/meetings/meetingTime";
import type { Meeting, MyDay, MyDealCycle, MyMeeting } from "@/shared/api/generated/model";
import type { QueueEntry } from "../queue/group";

const HOUR = 3_600_000;

export interface EndedMeeting {
  id: string;
  title: string;
  at: string;
  /** The deal cycle is asking for notes, not just an outcome. */
  noNotes: boolean;
}

export type NowState =
  | { kind: "meeting"; meeting: Meeting; brief: MyMeeting | null; soon: boolean }
  | { kind: "ended"; meeting: EndedMeeting }
  | { kind: "next"; entry: QueueEntry }
  | { kind: "clear"; next: Meeting | null };

/**
 * What the page leads with: the meeting within three hours or under way, then the one that's just finished, then the top of
 * the queue. Calls with no account yet are real ones too (today's list leaves them out until they're linked).
 */
export function nowState(day: MyDay, cycle: MyDealCycle | undefined, entries: QueueEntry[], now: Date): NowState {
  const at = now.getTime();
  const today = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime();
  const tomorrow = today + 24 * HOUR;
  const known = new Set(day.meetings.map((m) => m.id));
  const unlinked = (day.to_link ?? []).filter((m) => !known.has(m.id) && new Date(m.at).getTime() >= today && new Date(m.at).getTime() < tomorrow);
  const meetings = [...day.meetings, ...unlinked].sort((a, b) => new Date(a.at).getTime() - new Date(b.at).getTime());
  const open = meetings.filter((m) => (m.status ?? "scheduled") === "scheduled" && new Date(m.at).getTime() > at - LIVE_MS);

  const current = open.find((m) => new Date(m.at).getTime() <= at + 3 * HOUR);
  if (current) {
    const soon = new Date(current.at).getTime() - at <= 10 * 60_000;
    return { kind: "meeting", meeting: current, brief: cycle?.briefs.find((row) => row.meeting_id === current.id) ?? null, soon };
  }

  const justEnded = (when: string) => {
    const time = new Date(when).getTime();
    return time <= at - LIVE_MS && time >= at - LIVE_MS - 2 * HOUR;
  };
  const missing = cycle?.missing_notes.find((row) => justEnded(row.scheduled_at));
  if (missing) return { kind: "ended", meeting: { id: missing.meeting_id, title: missing.title ?? missing.deal_name, at: missing.scheduled_at, noNotes: true } };
  const unlogged = day.to_close.find((m) => justEnded(m.at));
  if (unlogged) return { kind: "ended", meeting: { id: unlogged.id, title: unlogged.title, at: unlogged.at, noNotes: false } };

  if (entries.length) return { kind: "next", entry: entries[0] };
  return { kind: "clear", next: open[0] ?? null };
}

/** The row the Now card is already showing, so the list below doesn't say it again. */
export function shownByNow(state: NowState): (id: string) => boolean {
  if (state.kind === "ended") return (id) => id === `missing_notes:${state.meeting.id}` || id === `log_outcome:${state.meeting.id}`;
  if (state.kind === "next") {
    const { entry } = state;
    const ids = new Set(entry.type === "group" ? entry.items.map((item) => item.id) : [entry.item.id]);
    return (id) => ids.has(id);
  }
  return () => false;
}

/** Whether the card's button is the page's main action, ahead of the first row. */
export function nowHoldsInk(state: NowState): boolean {
  return state.kind === "ended" || state.kind === "next" || (state.kind === "meeting" && state.soon);
}
