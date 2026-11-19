import type { DraftCard, ReviewPage } from "@/shared/api/generated/model";

/** The people a link names (`?people=id,id`): a bell about a pause sent back opens Review & send for just them. */
export const peopleOf = (value: string | null): ReadonlySet<string> | null => {
  const ids = (value ?? "").split(",").map((id) => id.trim()).filter(Boolean);
  return ids.length ? new Set(ids) : null;
};

const CARD_LISTS = ["needs_you", "replies", "due_today", "overdue", "approved", "upcoming", "sent_today", "waiting_for_watchtower"] as const;

/** The page with only those people's cards (and pauses); the rest is untouched. Null people: the page as it is. */
export function narrowToPeople(data: ReviewPage | undefined, people: ReadonlySet<string> | null): ReviewPage | undefined {
  if (!data || !people) return data;
  const keep = (cards: DraftCard[] | undefined) => (cards ?? []).filter((card) => people.has(card.contact.id));
  const narrowed = { ...data, paused: data.paused.filter((pause) => people.has(pause.contact_id)) } as ReviewPage;
  for (const key of CARD_LISTS) narrowed[key] = keep(data[key]);
  return narrowed;
}

/** How many of the named people have something on the page now. */
export const peopleShown = (data: ReviewPage | undefined, people: ReadonlySet<string> | null): number => {
  if (!data || !people) return 0;
  const seen = new Set<string>(data.paused.map((pause) => pause.contact_id));
  for (const key of CARD_LISTS) for (const card of data[key] ?? []) seen.add(card.contact.id);
  return seen.size;
};
