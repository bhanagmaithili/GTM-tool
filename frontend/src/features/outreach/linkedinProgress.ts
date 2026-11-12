import type { DraftCard, ReviewPage } from "@/shared/api/generated/model";
import { clockTime } from "./goesOut";

/**
 * Where a LinkedIn step stands now that Watchtower 0.3.9 confirms what a rep sends by hand (Rakesh, 5 Nov 2026): the rep clicks Open link,
 * the card says Waiting for Watchtower to confirm, and the moment Watchtower sees it sent the card says Confirmed. The fields are the server's;
 * they're read through this one place so the screens agree on them.
 */
export interface WatchtowerTagShape {
  state: "confirmed" | "waiting" | "rep_word" | "rep_marked";
  at?: string | null;
  why?: string | null;
}

export interface LinkedInProgress {
  watchtower_tag?: WatchtowerTagShape | null;
  linkedin_state?: "waiting_for_linkedin" | "confirmed" | null;
  linkedin_clicked_at?: string | null;
  linkedin_confirmed_at?: string | null;
  /** The rep's Watchtower is 0.3.9 and was heard from in the last 3 days: it will report this step. */
  linkedin_running?: boolean;
}

export type WithProgress<T> = T & LinkedInProgress;
export const progressOf = <T extends object>(item: T): LinkedInProgress => item as WithProgress<T>;
export const isWaitingForLinkedIn = (item: object | null | undefined): boolean => Boolean(item) && progressOf(item as object).linkedin_state === "waiting_for_linkedin";
/** The queue screens poll, quickly, only while some step is waiting on LinkedIn. */
export const POLL_WHILE_WAITING = 3_000;
export const anyWaiting = (items: readonly object[] | undefined): boolean => Boolean(items?.some(isWaitingForLinkedIn));
/** Waiting this long with Watchtower seen lately: say so, plainly. */
export const HINT_AFTER_MS = 3 * 60_000;

export function hintDue(item: object, now: Date): boolean {
  const clicked = progressOf(item).linkedin_clicked_at;
  return isWaitingForLinkedIn(item) && Boolean(clicked) && now.getTime() - new Date(clicked as string).getTime() > HINT_AFTER_MS;
}

/** Review & send reads again every few seconds while a LinkedIn step waits on any of its lists, and at its usual pace otherwise. */
export function reviewPollInterval(data: ReviewPage | undefined): number {
  const lists = data ? [data.approved, data.waiting_for_watchtower, data.needs_you, data.due_today, data.overdue] : [];
  return anyWaiting(lists.flatMap((list) => list ?? [])) ? POLL_WHILE_WAITING : 20_000;
}

/** "LinkedIn connect at 10:33", for a step that was confirmed. */
export function clockLine(card: DraftCard): string {
  const at = progressOf(card).linkedin_confirmed_at;
  return `${card.channel_label}${at ? ` at ${clockTime(at)}` : ""}`;
}

/** The one honest tag for a LinkedIn step. A confirmation the screen has just seen (useJustConfirmed) beats the tag it was loaded with; a server without tags falls back to the state. */
export function tagOf(item: object): WatchtowerTagShape | null {
  const { watchtower_tag: tag, linkedin_state: state, linkedin_confirmed_at: confirmed } = progressOf(item);
  if (state === "confirmed") return { state: "confirmed", at: confirmed ?? tag?.at ?? null };
  if (tag) return tag;
  return state === "waiting_for_linkedin" ? { state: "waiting" } : null;
}

export function tagWords(item: object, now?: Date): string | null {
  const tag = tagOf(item);
  if (!tag) return null;
  if (tag.state === "confirmed") return tag.at ? `Watchtower confirmed · ${clockTime(tag.at, now)}` : "Watchtower confirmed";
  // Opened but not marked sent (still approved, not checking): the rep has not finished it on LinkedIn as far as anyone knows.
  if (tag.state === "waiting" && (item as { status?: string }).status === "approved") return "Opened, not sent yet: finish it on LinkedIn";
  return { waiting: "Waiting for Watchtower to confirm", rep_word: "Done on the rep's word", rep_marked: "Marked sent by the rep" }[tag.state];
}
