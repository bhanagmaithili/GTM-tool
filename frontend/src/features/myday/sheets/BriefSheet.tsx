import { Video } from "lucide-react";
import { Link } from "react-router-dom";

import { dayLabel, timeOf } from "@/features/meetings/meetingTime";
import { Markdown } from "@/features/zippy/Markdown";
import { useGetDealCycle } from "@/shared/api/generated/deal-cycle/deal-cycle";
import type { Meeting } from "@/shared/api/generated/model";
import { formatRelative } from "@/shared/lib/format";
import { Button, Dialog, ErrorState, Skeleton } from "@/shared/ui";
import { FROM_MY_DAY } from "../queue/kinds/rowText";
import { attendeeList } from "./attendees";

/** What a rep walks in with, a click away rather than printed across the page. */
export function BriefSheet({ meeting: m, now, onClose }: { meeting: Meeting; now: Date; onClose: () => void }) {
  const dealId = m.deal?.id;
  const query = useGetDealCycle(dealId ?? "", { query: { enabled: Boolean(dealId) } });
  const view = query.data;
  const people = attendeeList(view?.attendees);
  return (
    <Dialog
      open
      onOpenChange={(open) => !open && onClose()}
      side="right"
      title={m.title}
      description={`${dayLabel(m.at, now)}, ${timeOf(m.at)}${m.deal ? ` · ${m.deal.name}` : ""}`}
      footer={
        <>
          {m.url ? (
            <Button asChild>
              <a href={m.url} target="_blank" rel="noreferrer">
                <Video /> Join
              </a>
            </Button>
          ) : null}
          <Button asChild>
            <Link to={`/meetings/${m.id}`} state={FROM_MY_DAY}>
              Open meeting
            </Link>
          </Button>
          {dealId ? (
            <Button asChild>
              <Link to={`/deals/${dealId}?tab=cycle`} state={FROM_MY_DAY}>
                Open deal
              </Link>
            </Button>
          ) : null}
        </>
      }
    >
      <div className="flex flex-col gap-4 text-sm">
        {query.isLoading ? <Skeleton className="h-48" /> : null}
        {query.error ? <ErrorState title="The brief didn't load" /> : null}
        {!dealId ? <p className="text-fg-muted">There's no deal on this meeting yet, so there's no brief.</p> : null}
        {view && !view.brief && !view.highlights ? <p className="text-fg-muted">The brief's on its way.</p> : null}
        {view?.highlights ? <p className="whitespace-pre-wrap break-words rounded-md bg-surface-raised px-3 py-2 text-fg">{view.highlights}</p> : null}
        {people.length ? (
          <section className="flex flex-col gap-1">
            <h3 className="text-xs font-medium text-fg-muted">Who's joining</h3>
            <ul className="flex flex-col gap-0.5">
              {people.map((person) => (
                <li key={person} className="break-words text-fg">
                  {person}
                </li>
              ))}
            </ul>
          </section>
        ) : null}
        {view?.brief ? (
          <section className="flex flex-col gap-1">
            <h3 className="text-xs font-medium text-fg-muted">The full brief{view.brief_at ? ` · updated ${formatRelative(view.brief_at, now)}` : ""}</h3>
            <Markdown text={view.brief} />
          </section>
        ) : null}
      </div>
    </Dialog>
  );
}
