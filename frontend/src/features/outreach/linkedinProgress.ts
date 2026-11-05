import type { DraftCard, ReviewPage } from "@/shared/api/generated/model";
import apiFetch from "@/shared/api/http";
import { clockTime } from "./goesOut";

/**
 * Where a LinkedIn step stands now that Watchtower 0.3.9 confirms what a rep sends by hand (Rakesh, 5 Nov 2026): the rep clicks Open link,
 * the card says it's waiting for LinkedIn, and the moment Watchtower sees it sent the card says Confirmed. The fields are the server's;
 * they're read through this one place so the screens agree on them.
 */
export interface LinkedInProgress {
  linkedin_state?: "waiting_for_linkedin" | "confirmed" | null;
  linkedin_clicked_at?: string | null;
  linkedin_confirmed_at?: string | null;
  /** The conversation to open when we know it, else the profile. */
  linkedin_thread_url?: string | null;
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

/** The rep opened LinkedIn for this step: it's waiting for LinkedIn from now. Safe to call twice. */
export const markLinkedInOpened = (draftId: string) => apiFetch<DraftCard>(`/api/v2/outreach/drafts/${draftId}/linkedin-opened`, { method: "POST" });
