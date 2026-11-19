import { useMemo, useState } from "react";

import type { DraftCard } from "@/shared/api/generated/model";
import { theirClock } from "@/shared/lib/zones";
import { MultiSelect } from "@/shared/ui";

const NO_ZONE = "Time zone unknown";
const zoneOf = (card: DraftCard) => theirClock(card.contact.timezone)?.region ?? NO_ZONE;

/** The distinct values of a list with how many each has, the biggest first: what a filter offers. */
function countBy(list: DraftCard[], key: (card: DraftCard) => string, label: (card: DraftCard) => string) {
  const seen = new Map<string, { value: string; label: string; count: number }>();
  for (const card of list) {
    const value = key(card);
    const entry = seen.get(value) ?? { value, label: label(card), count: 0 };
    entry.count += 1;
    seen.set(value, entry);
  }
  return [...seen.values()].sort((a, b) => b.count - a.count || a.label.localeCompare(b.label));
}

/**
 * Due today narrowed by the kinds of step (call, LinkedIn, email...) and by where the people are, one or several of each (Rakesh, 19 Nov 2026). Only what's in the list is offered.
 * ``shown`` is what's left, ``calls`` the calls in it with a number to dial that isn't known to be wrong (what Start calling runs through), ``controls`` the two dropdowns.
 */
export function useDueFilters(due: DraftCard[] | undefined) {
  const [activity, setActivity] = useState<string[]>([]);
  const [zone, setZone] = useState<string[]>([]);
  const all = useMemo(() => due ?? [], [due]);
  const activities = useMemo(() => countBy(all, (card) => card.channel, (card) => card.channel_label), [all]);
  const zones = useMemo(() => countBy(all, zoneOf, zoneOf), [all]);
  const shown = useMemo(() => all.filter((card) => (!activity.length || activity.includes(card.channel)) && (!zone.length || zone.includes(zoneOf(card)))), [all, activity, zone]);
  // A number a rep already marked wrong isn't dialled again (20 Nov 2026): its card stays in the list, with the number shown as wrong, and Start calling runs past it.
  const calls = useMemo(() => shown.filter((card) => card.channel === "call_task" && card.contact.phone && card.contact.phone_status !== "invalid"), [shown]);
  const controls = all.length ? (
    <div className="flex flex-wrap items-center gap-1.5">
      <MultiSelect label="Activity" options={activities.map((entry) => ({ value: entry.value, label: `${entry.label} (${entry.count})` }))} value={activity} onChange={setActivity} />
      <MultiSelect label="Time zone" options={zones.map((entry) => ({ value: entry.value, label: `${entry.label} (${entry.count})` }))} value={zone} onChange={setZone} />
    </div>
  ) : null;
  return { shown, calls, controls };
}
