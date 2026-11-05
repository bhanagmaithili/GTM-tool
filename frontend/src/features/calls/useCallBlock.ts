import { useCallback, useMemo, useState } from "react";

import type { PicklistOption } from "@/shared/api/generated/model";
import { hasFlag } from "@/shared/lib/picklists";
import { hoursFirst } from "@/shared/lib/zones";
import type { CallTarget } from "./CallScreen";

interface Callable {
  id: string;
  name: string;
  phone: string | null;
  status: string | null;
  timezone?: string | null;
  timezone_source?: string | null;
}

type Queued = Pick<Callable, "id" | "name" | "phone">;

/**
 * A call block over the rep's current list: open one prospect, and "Save &
 * call next" moves to the next one that has a phone, skipping statuses the
 * workspace marks as not to be called (DND by default). The queue is fixed
 * when the block starts, so the list re-sorting after each save can't send
 * the rep back to someone they just called.
 */
/** The most people one run takes (CRM Agent, 5 Nov): a many-account search could otherwise queue hundreds of calls. */
export const CALL_CAP = 300;

// Known to be in their hours first; an unknown time zone never leaves the run (spec 53.6).
function ordered<T extends Callable>(rows: T[] | undefined, statuses: PicklistOption[] | undefined): T[] {
  return hoursFirst((rows ?? []).filter((row) => Boolean(row.phone) && !hasFlag(statuses, row.status, "no_calls")), (row) => row);
}

function callList(rows: Callable[] | undefined, statuses: PicklistOption[] | undefined): Queued[] {
  return ordered(rows, statuses).map(({ id, name, phone }) => ({ id, name, phone }));
}

/** Who a run would call, in the order it calls them, and how many could be called before the cap. */
export function planRun<T extends Callable>(rows: T[], statuses: PicklistOption[] | undefined, cap = CALL_CAP): { rows: T[]; total: number } {
  const all = ordered(rows, statuses);
  return { rows: all.slice(0, cap), total: all.length };
}

export function useCallBlock(rows: Callable[] | undefined, statuses: PicklistOption[] | undefined) {
  const [target, setTarget] = useState<CallTarget | null>(null);
  const [queue, setQueue] = useState<Queued[]>([]);
  const list = useMemo(() => callList(rows, statuses), [rows, statuses]);
  const index = target ? queue.findIndex((row) => row.id === target.prospectId) : -1;
  const following = index >= 0 ? queue[index + 1] : undefined;

  const open = useCallback(
    (prospectId: string, phone?: string | null) => {
      setQueue(list);
      setTarget({ prospectId, phone, dialOnOpen: true });
    },
    [list],
  );
  /** A run over rows the list doesn't hold, e.g. everything a many-account search found, not only its page. Returns how many can be called. */
  const startWith = useCallback(
    (all: Callable[]) => {
      const wanted = callList(all, statuses).slice(0, CALL_CAP);
      if (!wanted.length) return 0;
      setQueue(wanted);
      setTarget({ prospectId: wanted[0].id, phone: wanted[0].phone, dialOnOpen: true });
      return wanted.length;
    },
    [statuses],
  );
  return {
    startWith,
    target,
    next: following ? { id: following.id, name: following.name || "the next prospect" } : null,
    /** The first callable prospect in the list, or null when nobody on it can be called. */
    first: list[0] ?? null,
    open,
    advance: (prospectId: string) => setTarget({ prospectId, phone: queue.find((row) => row.id === prospectId)?.phone, dialOnOpen: true }),
    close: () => setTarget(null),
  };
}
