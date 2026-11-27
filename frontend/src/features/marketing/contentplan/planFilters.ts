import type { SlotItem } from "./planApi";

/** The Monday (YYYY-MM-DD) of the week a date falls in. Works on the date's own digits, so no time zone moves it. */
export function weekStart(date: string): string {
  const d = new Date(`${date}T00:00:00Z`);
  d.setUTCDate(d.getUTCDate() - ((d.getUTCDay() + 6) % 7));
  return d.toISOString().slice(0, 10);
}

export function weekLabel(monday: string): string {
  return `Week of ${new Date(`${monday}T00:00:00Z`).toLocaleDateString("en-GB", { day: "numeric", month: "short", timeZone: "UTC" })}`;
}

export const weeksOf = (items: SlotItem[]) => [...new Set(items.filter((i) => i.publish_on).map((i) => weekStart(i.publish_on as string)))].sort();
export const ownersOf = (items: SlotItem[]) => [...new Map(items.filter((i) => i.owner).map((i) => [i.owner!.id, i.owner!.name])).entries()].sort((a, b) => a[1].localeCompare(b[1]));

export function matches(item: SlotItem, week: string, owner: string): boolean {
  if (week && (!item.publish_on || weekStart(item.publish_on) !== week)) return false;
  return !owner || item.owner?.id === owner;
}

/** The plain line after Create slots now: how many were made, and the per-channel note of each channel that made none. */
export function createdLines(result: { created: number; channels: { channel: string; created: number; note?: string | null }[] }): string[] {
  return [`${result.created} ${result.created === 1 ? "slot" : "slots"} made`, ...result.channels.filter((c) => !c.created && c.note).map((c) => ((c.note as string).toLowerCase().startsWith(c.channel.toLowerCase()) ? (c.note as string) : `${c.channel}: ${c.note}`))];
}

export const RISK_DAYS = 3; // a slot not done is At risk from 3 days before its publish date, Overdue after it
const DAY_MS = 86_400_000;

/** Whole days from today to a date (YYYY-MM-DD), by the digits of both dates, so no time zone moves it. Negative: the date has passed. */
export function daysUntil(date: string, today: Date = new Date()): number {
  return Math.round((Date.parse(`${date}T00:00:00Z`) - Date.UTC(today.getFullYear(), today.getMonth(), today.getDate())) / DAY_MS);
}

/** The brief fields a slot still lacks, in the words a person uses (the server's longer sentences boiled down, each once). */
export function missingNames(missing: string[]): string[] {
  const names = missing.map((m) => (/topic/i.test(m) ? "topic" : /keyword/i.test(m) ? "keywords" : /reader/i.test(m) ? "reader" : /angle/i.test(m) ? "angle" : m.toLowerCase()));
  return [...new Set(names)];
}

export interface Risk {
  level: "overdue" | "risk";
  text: string;
}

/** Overdue (the publish date has passed) or At risk (within RISK_DAYS of it) for a slot that is not done, with the reason in words. Null for a done slot, one with no date, or one with time to spare. */
export function slotRisk(item: SlotItem, today: Date = new Date()): Risk | null {
  if (!item.publish_on || item.lane === "done") return null;
  const left = daysUntil(item.publish_on, today);
  if (left > RISK_DAYS) return null;
  const waiting = item.slot_state === "to_plan" ? (item.missing.length ? `still missing ${missingNames(item.missing).join(", ")}` : "its brief is not complete") : item.slot_state === "in_queue" ? "not started yet" : item.lane === "needs_attention" ? "needs attention" : "not finished yet";
  const when = left < 0 ? `Overdue by ${-left} ${-left === 1 ? "day" : "days"}` : left === 0 ? "Due today" : `Due in ${left} ${left === 1 ? "day" : "days"}`;
  return { level: left < 0 ? "overdue" : "risk", text: `${when}, ${waiting}` };
}

/** A case study channel: its slots also take the PCS team's inputs. */
export const isCaseStudy = (channel: string | null | undefined) => /case stud/i.test(channel ?? "");

/** The lines of a list of web addresses that are not one a person can fix at once (the server holds the stricter rule). */
export const badAddresses = (lines: string[]): string[] => lines.map((l) => l.trim()).filter((l) => l && !/^https?:\/\/[^\s/]+\.[^\s/]+/i.test(l));

/** A LinkedIn channel (the company page or founder and leader posts): its topics can come from trending news. */
export const isLinkedIn = (channel: string | null | undefined) => /linkedin/i.test(channel ?? "");
