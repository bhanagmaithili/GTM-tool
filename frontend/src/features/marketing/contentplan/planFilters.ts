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
