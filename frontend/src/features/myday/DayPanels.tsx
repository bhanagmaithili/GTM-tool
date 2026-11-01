import { useQueryClient } from "@tanstack/react-query";
import { BriefcaseBusiness, FileText, Video } from "lucide-react";
import type { ReactNode } from "react";
import { Link, useNavigate } from "react-router-dom";

import { IgnoreMeeting } from "@/features/meetings/IgnoreMeeting";
import { getGetMyDayQueryKey } from "@/shared/api/generated/my-day/my-day";
import type { CatchUp, Meeting, Suggestion } from "@/shared/api/generated/model";
import { notifications } from "@/shared/api/legacy";
import { cn } from "@/shared/lib/cn";
import { formatRelative, humanize } from "@/shared/lib/format";
import { Button, Tag, toast } from "@/shared/ui";

interface PanelProps {
  tour?: string;
  title: string;
  count?: number;
  children: ReactNode;
  tone?: "danger";
  className?: string;
}

export function Panel({ title, count, children, tone, className, tour }: PanelProps) {
  return (
    <section className={cn("flex min-w-0 flex-col gap-2", className)} data-tour={tour}>
      <h2 className={cn("flex items-center gap-2 text-sm font-semibold", tone === "danger" ? "text-danger" : "text-fg")}>
        {title}
        {count !== undefined ? <span className="text-xs font-normal text-fg-muted tabular-nums">{count}</span> : null}
      </h2>
      {children}
    </section>
  );
}

// So the meeting page's back link returns here.
const FROM_MY_DAY = { backTo: "/my-day", backLabel: "My day" };
const time = (at: string) =>
  new Date(at).toLocaleTimeString(undefined, {
    hour: "numeric",
    minute: "2-digit",
  });

/** Today's meetings in order, with the Deal Assistant's brief, which lives on the deal, and the link to join. */
export function MeetingsToday({ meetings, now, canAct = false }: { meetings: Meeting[]; now: Date; canAct?: boolean }) {
  if (!meetings.length) return <p className="text-sm text-fg-muted">No meetings today.</p>;
  return (
    <ol className="flex flex-col gap-2">
      {meetings.map((m) => {
        const past = new Date(m.at) < now;
        return (
          <li key={m.id} className={cn("rounded-lg border border-line p-2.5 text-sm", past && "opacity-70")}>
            <div className="flex items-center gap-2">
              <span className="font-semibold text-fg tabular-nums">{time(m.at)}</span>
              {m.call_level ? <Tag color="purple">{m.call_level}</Tag> : null}
              {m.meeting_type ? <Tag>{humanize(m.meeting_type)}</Tag> : null}
            </div>
            <Link to={`/meetings/${m.id}`} state={FROM_MY_DAY} className="mt-1 block font-medium text-fg hover:underline">
              {m.title}
            </Link>
            <div className="mt-0.5 flex flex-wrap gap-x-2 text-xs text-fg-muted">
              {m.account ? (
                <Link to={`/accounts/${m.account.id}`} className="hover:underline">
                  {m.account.name}
                </Link>
              ) : null}
              {m.deal ? (
                <Link to={`/deals/${m.deal.id}`} className="hover:underline">
                  {m.deal.name}
                </Link>
              ) : null}
            </div>
            <div className="mt-2 flex flex-wrap gap-1.5">
              {m.url && !past ? (
                <Button asChild size="sm" variant="primary">
                  <a href={m.url} target="_blank" rel="noreferrer">
                    <Video /> Join
                  </a>
                </Button>
              ) : null}
              <Button asChild size="sm">
                <Link to={`/meetings/${m.id}${past ? "?tab=outcome" : ""}`} state={FROM_MY_DAY}>
                  <FileText /> {past ? "Log the outcome" : m.has_brief ? "Read the brief" : "Prep"}
                </Link>
              </Button>
              {canAct ? <IgnoreMeeting meetingId={m.id} /> : null}
            </div>
          </li>
        );
      })}
    </ol>
  );
}

/** Decisions the CRM can't make for you: a meeting was booked, so does it need a deal, or is the one it has the right one? */
export function Suggestions({ items, now, personId }: { items: Suggestion[]; now: Date; personId?: string }) {
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const refresh = () => void queryClient.invalidateQueries({ queryKey: getGetMyDayQueryKey() });
  const accept = async (item: Suggestion) => {
    try {
      const result = await notifications.accept(item.notification_id);
      refresh();
      if (result.deal_id) {
        if (!item.has_open_deal) toast.success("Deal created");
        navigate(`/deals/${result.deal_id}`);
      }
    } catch (error) {
      toast.error(error instanceof Error ? error.message : item.has_open_deal ? "The deal didn't open" : "The deal wasn't created");
    }
  };
  const dismiss = async (item: Suggestion) => {
    try {
      await notifications.dismiss(item.notification_id);
      refresh();
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "That didn't work");
    }
  };
  return (
    <ul className="flex flex-col gap-2">
      {items.map((item) => (
        <li key={item.notification_id} className="rounded-lg border border-line p-2.5 text-sm">
          <div className="flex items-start gap-2">
            <BriefcaseBusiness aria-hidden className="mt-0.5 size-4 shrink-0 text-accent" />
            <div className="min-w-0">
              <div className="font-medium text-fg">{item.title}</div>
              {item.body ? <p className="text-fg-muted">{item.body}</p> : null}
              <div className="text-xs text-fg-subtle">{formatRelative(item.at, now)}</div>
            </div>
          </div>
          {personId ? null : (
            <div className="mt-2 flex gap-1.5">
              <Button size="sm" variant="primary" onClick={() => void accept(item)}>
                {item.has_open_deal ? "Open the deal" : "Create the deal"}
              </Button>
              <Button size="sm" variant="ghost" onClick={() => void dismiss(item)}>
                Not now
              </Button>
            </div>
          )}
        </li>
      ))}
    </ul>
  );
}

const plural = (count: number, one: string, many: string) => `${count} ${count === 1 ? one : many}`;

/** Work overdue for more than a week, kept off today's list: close it or give it a real date. */
export function CatchUpNote({ catchUp, personId }: { catchUp: CatchUp; personId?: string }) {
  const what = [catchUp.tasks ? plural(catchUp.tasks, "task", "tasks") : null, catchUp.followups ? plural(catchUp.followups, "follow-up", "follow-ups") : null]
    .filter(Boolean)
    .join(" and ");
  const since = catchUp.oldest
    ? new Date(catchUp.oldest).toLocaleDateString(undefined, {
        day: "numeric",
        month: "short",
      })
    : null;
  return (
    <div className="rounded-lg border border-line p-2.5 text-sm">
      <p className="text-fg">
        {what} {catchUp.tasks + catchUp.followups === 1 ? "has" : "have"} been overdue for more than a week{since ? `, the oldest since ${since}` : ""}.
      </p>
      <p className="mt-0.5 text-fg-muted">Close what's done and give the rest a real date, so this page stays about today.</p>
      <div className="mt-2 flex flex-wrap gap-1.5">
        {catchUp.tasks ? (
          <Button asChild size="sm">
            <Link to={personId ? `/tasks?scope=team&assignee=${personId}&due=overdue` : "/tasks?due=overdue"}>Review tasks</Link>
          </Button>
        ) : null}
        {catchUp.followups && !personId ? (
          <Button asChild size="sm">
            <Link to="/prospects?mine=1&followup=overdue">Review follow-ups</Link>
          </Button>
        ) : null}
      </div>
    </div>
  );
}
