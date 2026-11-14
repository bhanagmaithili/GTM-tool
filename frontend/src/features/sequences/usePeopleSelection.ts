import type { ListSequencePeopleParams, PeopleBulkResult, PeopleLeft, PersonRow } from "@/shared/api/generated/model";
import { listSequencePeople } from "@/shared/api/generated/sequences/sequences";
import { fetchAllPages, useRowSelection } from "@/shared/lib/useRowSelection";

export type PickedPerson = PersonRow & { id: string };
/** The People tab's choices (state, whose, AE, SDR, rep, search, missing data, and any filter added later) without its paging. */
export type PeopleFilters = Omit<ListSequencePeopleParams, "limit" | "offset">;

const OPEN = ["active", "paused", "queued"];
/** The server takes this many at once; more go in turns. */
export const CHUNK = 500;

export const withId = (rows: PersonRow[] | undefined): PickedPerson[] | undefined => rows?.map((row) => ({ ...row, id: row.enrollment_id }));

/** People ticked on a sequence's People tab, across pages, or everyone who matches its filters. A changed filter clears it. */
export function usePeopleSelection(sequenceId: string, pageRows: PickedPerson[] | undefined, total: number, filters: PeopleFilters) {
  return useRowSelection(pageRows, total, filters, async (matching) =>
    withId(await fetchAllPages(async (limit, offset) => {
      const page = await listSequencePeople(sequenceId, { ...matching, limit, offset });
      return { items: page.items, total: page.total ?? page.items.length };
    })) ?? [],
  );
}

/** Only someone still in the sequence can be taken out or moved. */
export const stillIn = (rows: PickedPerson[]): string[] => rows.filter((row) => OPEN.includes(row.status)).map((row) => row.enrollment_id);

/** One bulk action over any number of people, 500 at a time, added up. */
export async function inTurns(ids: string[], send: (ids: string[]) => Promise<PeopleBulkResult>): Promise<PeopleBulkResult> {
  const sum: { done: number; queued: number; left: PeopleLeft[]; to_sequence?: string | null } = { done: 0, queued: 0, left: [] };
  for (let start = 0; start < ids.length; start += CHUNK) {
    const part = await send(ids.slice(start, start + CHUNK));
    sum.done += part.done;
    sum.queued += part.queued ?? 0;
    sum.left.push(...(part.left ?? []));
    sum.to_sequence = part.to_sequence ?? sum.to_sequence;
  }
  return sum;
}
