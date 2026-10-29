import { Check, CircleDashed } from "lucide-react";
import type { ReactNode } from "react";

import { useQueryClient } from "@tanstack/react-query";

import { getGetMeetingPrepQueryKey, startMeetingPrep, useGetMeetingPrep } from "@/shared/api/generated/meetings/meetings";
import type { MeetingDetail } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { cn } from "@/shared/lib/cn";
import { Button, toast } from "@/shared/ui";
import type { MeetingAi } from "./useMeetingAi";

interface Props {
  meeting: MeetingDetail;
  ai: MeetingAi;
  canEdit: boolean;
  canIntel: boolean;
  onLink: () => void;
  onAttendees: () => void;
}

function Item({ done, label, detail, action }: { done: boolean; label: string; detail?: string; action?: ReactNode }) {
  return (
    <li className="flex items-center gap-2 py-1.5">
      {done ? <Check aria-hidden className="size-4 shrink-0 text-success" /> : <CircleDashed aria-hidden className="size-4 shrink-0 text-fg-subtle" />}
      <span className={cn("text-sm", done ? "text-fg" : "font-medium text-fg")}>{label}</span>
      {detail ? <span className="truncate text-xs text-fg-muted">{detail}</span> : null}
      {!done && action ? <span className="ml-auto shrink-0">{action}</span> : null}
    </li>
  );
}

/** The SOP's prep call, as a checklist: each gap has its fix right there. */
export function Readiness({ meeting: m, canEdit, canIntel, onLink, onAttendees }: Props) {
  const queryClient = useQueryClient();
  const prep = useGetMeetingPrep(m.id);
  const prepared = Boolean(prep.data?.brief);
  const running = prep.data?.run?.status === "running";
  const prepare = () =>
    startMeetingPrep(m.id)
      .then(() => void queryClient.invalidateQueries({ queryKey: getGetMeetingPrepQueryKey(m.id) }))
      .catch((error: unknown) => toast.error(isApiError(error) ? error.message : "Couldn't prepare the meeting"));
  const theirs = m.attendees.filter((person) => !person.internal);
  const titled = theirs.filter((person) => person.title).length;
  const steps = [
    {
      key: "account",
      done: Boolean(m.account),
      label: m.account ? `Account: ${m.account.name}` : "Link the account",
      action: canEdit ? <Button size="sm" onClick={onLink}>Link</Button> : null,
    },
    {
      key: "deal",
      done: Boolean(m.deal),
      label: m.deal ? `Deal: ${m.deal.name}` : "Link the deal",
      detail: m.deal ? undefined : "so stage, MEDDPICC and credit follow the meeting",
      action: canEdit ? <Button size="sm" onClick={onLink}>Link</Button> : null,
    },
    {
      key: "people",
      done: theirs.length > 0 && titled === theirs.length,
      label: theirs.length ? `${titled} of ${theirs.length} from their side have a title` : "Nobody from their side on the invite",
      detail: "Titles decide the call level and the SQL credit",
      action: <Button size="sm" onClick={onAttendees}>Attendees</Button>,
    },
    {
      key: "level",
      done: m.level.source === "manual",
      label: m.level.source === "manual" ? `Call level ${m.call_level} confirmed` : `Confirm the call level${m.call_level ? ` (suggested ${m.call_level})` : ""}`,
    },
    {
      // The researched prep covers the brief and the demo story; it runs when someone asks, as each run costs AI.
      key: "prep",
      done: prepared,
      label: prepared ? "Prep ready" : running ? "Preparing the meeting…" : "Prepare the meeting",
      action:
        canIntel && !prepared ? (
          <Button size="sm" loading={running} disabled={running} onClick={() => void prepare()}>
            Prepare
          </Button>
        ) : null,
    },
  ];
  const done = steps.filter((step) => step.done).length;
  return (
    <section aria-label="Ready for the meeting" className="rounded-lg border border-line p-3">
      <div className="mb-1 flex items-center gap-2">
        <h3 className="text-sm font-semibold text-fg">Ready?</h3>
        <span className="text-xs text-fg-muted tabular-nums">
          {done} of {steps.length}
        </span>
        <div className="ml-auto h-1.5 w-32 overflow-hidden rounded-full bg-surface-overlay" aria-hidden>
          <div className={cn("h-full rounded-full bg-success", ["w-0", "w-1/6", "w-2/6", "w-3/6", "w-4/6", "w-5/6", "w-full"][done])} />
        </div>
      </div>
      <ul className="divide-y divide-line-subtle">
        {steps.map(({ key, ...step }) => (
          <Item key={key} {...step} />
        ))}
      </ul>
    </section>
  );
}
