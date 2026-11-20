import { Link } from "react-router-dom";

import type { ListSequenceStepPeopleParams } from "@/shared/api/generated/model";
import { useListSequenceStepPeople } from "@/shared/api/generated/sequences/sequences";
import { formatDate, formatNumber } from "@/shared/lib/format";
import { Button, Dialog, ErrorState, Skeleton } from "@/shared/ui";
import { STATE_WORDS, type StepState } from "./stepStates";

const WHEN: Partial<Record<StepState, string>> = { done: "Done", waiting: "Due", skipped: "Skipped", reached: "", replies: "", meetings: "", bounced: "" };

export interface StepPick {
  number: number;
  summary: string;
  state: StepState;
  /** The number on the Results tab that was pressed: the list's own total is shown beside it, and the two are the same read. */
  count: number;
}

/**
 * The people behind one number of one step on a campaign's Results tab (20 Nov 2026): a 100-person campaign says how many are done and waiting at each step,
 * and this names them. The list is read with the same tier and segment the tab is narrowed to, so its total is the number that was pressed.
 */
export function StepPeopleSheet({ sequenceId, pick, narrow, onClose }: { sequenceId: string; pick: StepPick; narrow: Pick<ListSequenceStepPeopleParams, "abm_tier" | "segment">; onClose: () => void }) {
  const people = useListSequenceStepPeople(sequenceId, pick.number, { state: pick.state, ...narrow });
  const total = people.data?.total ?? pick.count;
  return (
    <Dialog open side="right" onOpenChange={(open) => !open && onClose()} title={`${formatNumber(total)} ${total === 1 ? "person" : "people"} ${STATE_WORDS[pick.state]}`} description={`Step ${pick.number}. ${pick.summary}`}>
      {people.isLoading ? (
        <Skeleton className="h-40" />
      ) : people.error || !people.data ? (
        <ErrorState title="The names didn't load" action={<Button onClick={() => void people.refetch()}>Try again</Button>} />
      ) : people.data.people.length ? (
        <>
          <ul className="divide-y divide-line-subtle">
            {people.data.people.map((person) => (
              <li key={person.enrollment_id} className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-0.5 py-2 text-sm">
                <span className="min-w-0">
                  <Link to={`/prospects/${person.prospect_id}`} className="font-medium text-fg hover:underline">
                    {person.name}
                  </Link>
                  <span className="block truncate text-xs text-fg-muted">{[person.title, person.account].filter(Boolean).join(" · ")}</span>
                </span>
                <span className="text-right text-xs text-fg-muted">
                  <span className="block">{[person.campaign, person.rep].filter(Boolean).join(" · ")}</span>
                  {person.at && WHEN[pick.state] ? (
                    <span className="block">
                      {WHEN[pick.state]} {formatDate(person.at)}
                    </span>
                  ) : null}
                </span>
              </li>
            ))}
          </ul>
          {people.data.total > people.data.people.length ? <p className="pt-2 text-xs text-fg-muted">Showing the first {formatNumber(people.data.people.length)} by name.</p> : null}
        </>
      ) : (
        <p className="text-sm text-fg-muted">Nobody.</p>
      )}
    </Dialog>
  );
}
