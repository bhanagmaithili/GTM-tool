import { Link2, Video } from "lucide-react";
import { Link } from "react-router-dom";

import { countdown, timeOf } from "@/features/meetings/meetingTime";
import { OutcomeQuick } from "@/features/meetings/OutcomeQuick";
import { ZippyMark } from "@/features/zippy/ZippyMark";
import { useGetDealCycle } from "@/shared/api/generated/deal-cycle/deal-cycle";
import type { Meeting } from "@/shared/api/generated/model";
import { Button, Tag } from "@/shared/ui";
import { attendeeList } from "../sheets/attendees";
import { anchors } from "../queue/anchors";
import { partsFor } from "../queue/kinds";
import { FROM_MY_DAY } from "../queue/kinds/rowText";
import type { RowContext } from "../queue/kinds/shared";
import { QueueGroupRow } from "../queue/QueueGroupRow";
import { Greyed, QueueRow } from "../queue/QueueRow";
import type { NowState } from "./nowState";

const CARD = "rounded-xl bg-surface-raised p-4 shadow-card";
const LABEL = "text-xs font-medium tracking-wide text-fg-subtle uppercase";

function MeetingNow({ state, ink, ctx }: { state: Extract<NowState, { kind: "meeting" }>; ink: boolean; ctx: RowContext }) {
  const { meeting: m, brief } = state;
  const deal = useGetDealCycle(m.deal?.id ?? "", { query: { enabled: Boolean(m.deal?.id), staleTime: 5 * 60_000 } });
  const people = attendeeList(deal.data?.attendees);
  const lead = people[0];
  const noAccount = !m.account && !m.deal;
  const linkAccount = (
    <Button asChild size="sm">
      <Link to={`/meetings/${m.id}?link=1`} state={FROM_MY_DAY}>
        <Link2 /> Link account
      </Link>
    </Button>
  );
  return (
    <>
      <p className="text-xs text-fg-muted tabular-nums">
        {timeOf(m.at)} · {countdown(m.at, ctx.now)}
      </p>
      <div className="mt-0.5 flex min-w-0 items-center gap-2">
        <Link to={`/meetings/${m.id}`} state={FROM_MY_DAY} className="truncate text-base font-semibold text-fg hover:underline">
          {m.title}
        </Link>
        {m.call_level ? (
          <span className="shrink-0">
            <Tag color="gray">{m.call_level}</Tag>
          </span>
        ) : null}
      </div>
      {lead ? (
        <p className="truncate text-sm text-fg-muted">
          {lead}
          {people.length > 1 ? ` · ${people.length} attendees` : ""}
        </p>
      ) : null}
      <div className="mt-3 flex flex-wrap items-center gap-x-3 gap-y-2">
        <span className="mr-auto inline-flex items-center gap-1.5 text-xs text-fg-muted">
          {noAccount ? (
            "No account linked yet"
          ) : brief?.brief_ready || m.has_brief ? (
            <>
              <ZippyMark className="size-3.5" /> Brief ready
            </>
          ) : (
            "Brief on its way"
          )}
        </span>
        {m.url ? (
          <Button asChild size="sm" variant={ink ? "primary" : "secondary"}>
            <a href={m.url} target="_blank" rel="noreferrer">
              <Video /> Join
            </a>
          </Button>
        ) : null}
        {noAccount ? (
          ctx.canAct ? (
            linkAccount
          ) : (
            <Greyed>{linkAccount}</Greyed>
          )
        ) : (
          <Button size="sm" data-tour="myday-open-brief" onClick={() => ctx.openBrief(m)}>
            Open brief
          </Button>
        )}
      </div>
    </>
  );
}

function EndedNow({ state, ink, ctx }: { state: Extract<NowState, { kind: "ended" }>; ink: boolean; ctx: RowContext }) {
  const { meeting } = state;
  const actions = (
    <>
      {meeting.noNotes ? null : <OutcomeQuick meetingId={meeting.id} status="scheduled" outcomes={ctx.outcomes} actions={ctx.meetingActions} />}
      <Button size="sm" variant={ink ? "primary" : "secondary"} data-tour="myday-add-notes" onClick={() => ctx.openNotes({ id: meeting.id, title: meeting.title })}>
        Add notes
      </Button>
    </>
  );
  return (
    <>
      <p className="text-xs text-fg-muted tabular-nums">Started {countdown(meeting.at, ctx.now)}</p>
      <p className="mt-0.5 truncate text-base font-semibold text-fg">How did {meeting.title} go?</p>
      {ctx.canAct ? <div className="mt-3 flex flex-wrap items-center justify-end gap-2">{actions}</div> : <Greyed className="mt-3 flex-wrap justify-end gap-2">{actions}</Greyed>}
    </>
  );
}

function Clear({ next, waiting }: { next: Meeting | null; waiting?: boolean }) {
  return (
    <>
      <p className="text-base font-semibold text-fg">{waiting ? "Nothing coming up." : "You're clear."}</p>
      {next ? <p className="text-sm text-fg-muted">Next meeting at {timeOf(next.at)}: {next.title}</p> : null}
    </>
  );
}

/** One thing at the top of the page: the meeting that's nearly here, the one that's just ended, or what to do first. */
export function NowCard({ state, ink, ctx }: { state: NowState; ink: boolean; ctx: RowContext }) {
  if (state.kind === "next") {
    const { entry } = state;
    // The list below leaves this row out, so training looks for it here.
    const tours = anchors(entry, new Set(), { at: 0 });
    return (
      <section data-tour="myday-now" aria-label="Up next" className="overflow-hidden rounded-xl bg-surface-raised shadow-card">
        <p className={`${LABEL} px-3 pt-3`}>Up next</p>
        <ul className="py-1">
          {entry.type === "group" ? (
            <QueueGroupRow group={entry} ctx={ctx} focused={false} ink={ink} {...tours} />
          ) : (
            <QueueRow parts={partsFor(entry.item, ctx)} id={`now:${entry.id}`} canAct={ctx.canAct} focused={false} ink={ink} {...tours} />
          )}
        </ul>
      </section>
    );
  }
  return (
    <section data-tour="myday-now" aria-label="Now" className={CARD}>
      <p className={LABEL}>Now</p>
      {state.kind === "meeting" ? <MeetingNow state={state} ink={ink} ctx={ctx} /> : state.kind === "ended" ? <EndedNow state={state} ink={ink} ctx={ctx} /> : <Clear next={state.next} waiting={state.waiting} />}
    </section>
  );
}
