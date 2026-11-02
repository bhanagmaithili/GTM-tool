import { useQueryClient } from "@tanstack/react-query";
import { Footprints, ListChecks, PhoneCall, Plus, Sun } from "lucide-react";
import { useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";

import { InboxItemRow } from "@/features/inbox/InboxItemRow";
import { useInboxActions } from "@/features/inbox/useInboxActions";
import { NewTaskDialog } from "@/features/tasks/NewTaskDialog";
import { TaskDetailSheet } from "@/features/tasks/TaskDetailSheet";
import { TaskWork } from "@/features/tasks/TaskWork";
import { useTaskActions } from "@/features/tasks/useTaskActions";
import { useTaskWork } from "@/features/tasks/useTaskWork";
import { getGetMyDayCountQueryKey, getGetMyDayQueryKey, useGetMyDay } from "@/shared/api/generated/my-day/my-day";
import type { Callable } from "@/shared/api/generated/model";
import { useListTeamMembers } from "@/shared/api/generated/team/team";
import { setFollowUp } from "@/shared/api/legacyWork";
import { useNow } from "@/shared/lib/useNow";
import { useMe } from "@/shared/session/me";
import { usePreference } from "@/shared/session/preferences";
import { Button, ErrorState, IconMark, Page, PageHeader, Select, Skeleton, toast } from "@/shared/ui";
import { mergeDay, weekOf } from "./dayItems";
import { CloseDates } from "./CloseDates";
import { useGetMyIntentAlerts } from "@/shared/api/generated/intent/intent";
import { MyHighIntent } from "@/features/intent/HighIntent";
import { CatchUpNote, MeetingsToday, Panel, Suggestions } from "./DayPanels";
import { DoNow } from "./DoNow";
import { FirstMeetingsToMark } from "./FirstMeetingsToMark";
import { LinkedInNudge } from "./LinkedInNudge";
import { MailboxNudge } from "./MailboxNudge";
import { MeetingsToClose } from "./MeetingsToClose";
import { MeetingsToLink } from "./MeetingsToLink";
import { LeaderHome } from "./leaders/LeaderHome";
import { MyNumbers } from "./MyNumbers";
import { DealsNeedingYou, NewLeads, Replies } from "./WorkLists";
import { StepRunner } from "./StepRunner";
import { MyDayCycle } from "@/features/dealcycle/MyDayCycle";
import { homeKind } from "@/shared/session/roles";

const TZ = Intl.DateTimeFormat().resolvedOptions().timeZone;
const TWO_MINUTES = 2 * 60_000;

interface Dial {
  prospectId: string;
  name: string;
  phone: string | null;
  cadenceTaskId?: string;
}

function greeting(now: Date): string {
  const hour = now.getHours();
  return hour < 12 ? "Good morning" : hour < 17 ? "Good afternoon" : "Good evening";
}

/** Everything that's yours to do today, the most urgent first, each one a click from done. */
export function MyDayPage() {
  const now = useNow();
  const queryClient = useQueryClient();
  const { data: me } = useMe();
  const { data: team } = useListTeamMembers({ query: { staleTime: 5 * 60_000 } });
  const [params, setParams] = useSearchParams();
  const person = me?.is_admin ? params.get("person") : null;
  const isMe = !person || person === me?.id;
  const intentAlerts = useGetMyIntentAlerts({ query: { enabled: isMe, refetchInterval: 5 * 60_000 } });
  const day = useGetMyDay({ tz: TZ, ...(person && !isMe ? { person } : {}) }, { query: { enabled: Boolean(me), refetchInterval: TWO_MINUTES } });
  const actions = useTaskActions();
  const inboxActions = useInboxActions();
  const work = useTaskWork();
  const [morningHour] = usePreference("tasks.morning_hour", 9);
  const [closeDatesSnoozed, snoozeCloseDates] = usePreference<string | null>("myday.close_dates_snoozed", null);
  const [openId, setOpenId] = useState<string | null>(null);
  const [newTask, setNewTask] = useState(false);
  const [stepping, setStepping] = useState(false);
  const [queue, setQueue] = useState<Dial[]>([]);
  const d = day.data;
  const items = useMemo(() => (d ? mergeDay(d.followups, d.tasks) : []), [d]);
  const canAct = isMe && !me?.impersonated_by;
  const home = homeKind(me?.role);
  const steps = items.flatMap((item) => (item.kind === "task" && item.task.kind === "sequence" && item.task.step && item.task.status === "open" ? [item.task] : []));

  // Every callback and call step due today, in the order the list shows them.
  const dials = items.flatMap((item): Dial[] => {
    if (item.kind === "followup") return item.followup.prospect.phone ? [{ prospectId: item.followup.prospect.id, name: item.followup.prospect.name, phone: item.followup.prospect.phone }] : [];
    const t = item.task;
    return t.status === "open" && t.step?.type === "call" && t.prospect?.phone ? [{ prospectId: t.prospect.id, name: t.prospect.name, phone: t.prospect.phone, cadenceTaskId: t.id }] : [];
  });
  const dial = (target: Dial, list: Dial[] = queue) => {
    setQueue(list);
    work.setCall({ prospectId: target.prospectId, phone: target.phone, cadenceTaskId: target.cadenceTaskId, dialOnOpen: true });
  };
  const current = queue.findIndex((entry) => entry.prospectId === work.call?.prospectId);
  const following = current >= 0 ? queue[current + 1] : undefined;
  const callPerson = (person: Callable) => dial({ prospectId: person.id, name: person.name, phone: person.phone }, []);
  // The full list: yours, or the teammate's whose day this is.
  const tasksHref = isMe ? "/tasks" : `/tasks?scope=team&assignee=${person}`;
  const refreshDay = () => {
    for (const key of [getGetMyDayQueryKey(), getGetMyDayCountQueryKey()]) void queryClient.invalidateQueries({ queryKey: key });
  };

  const moveFollowUp = async (prospectId: string, name: string, at: Date | null, previous: string) => {
    try {
      await setFollowUp(prospectId, at ? at.toISOString() : null);
      refreshDay();
      toast.success(at ? `Follow-up with ${name} moved` : `Follow-up with ${name} cleared`, {
        action: { label: "Undo", onClick: () => void setFollowUp(prospectId, previous).then(refreshDay) },
      });
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "The follow-up didn't move");
    }
  };

  const firstName = (d?.person.name ?? me?.name ?? "").split(" ")[0];
  const summary = d ? [`${d.counts.overdue} overdue`, `${d.counts.due_today} due today`, `${d.counts.meetings} ${d.counts.meetings === 1 ? "meeting" : "meetings"}`].join(" · ") : undefined;
  return (
    <Page>
      <PageHeader
        icon={
          <IconMark>
            <Sun />
          </IconMark>
        }
        title={isMe ? `${greeting(now)}, ${firstName}` : `${d?.person.name ?? "Their"}'s day`}
        meta={now.toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "long" })}
        description={summary}
        actions={
          <>
            {me?.is_admin && team ? (
              <Select aria-label="Whose day" value={person ?? me.id} onChange={(e) => setParams(e.target.value === me.id ? {} : { person: e.target.value }, { replace: true })} className="h-8 w-auto max-w-48">
                {team.map((member) => (
                  <option key={member.id} value={member.id}>
                    {member.id === me.id ? "My day" : member.name}
                  </option>
                ))}
              </Select>
            ) : null}
            <Button asChild size="sm">
              <Link to={tasksHref}>
                <ListChecks /> All tasks
              </Link>
            </Button>
            {canAct ? (
              <Button size="sm" onClick={() => setNewTask(true)}>
                <Plus /> New task
              </Button>
            ) : null}
            {canAct && steps.length ? (
              <Button size="sm" onClick={() => setStepping(true)}>
                <Footprints /> Work through steps ({steps.length})
              </Button>
            ) : null}
            {canAct && dials.length ? (
              <Button size="sm" variant="primary" onClick={() => dial(dials[0], dials)}>
                <PhoneCall /> Start calling ({dials.length})
              </Button>
            ) : null}
          </>
        }
      />
      {day.isLoading || !me ? (
        <div className="flex flex-col gap-4 p-4 md:p-6">
          <Skeleton className="h-16" />
          <Skeleton className="h-64" />
        </div>
      ) : day.error || !d ? (
        <ErrorState title="Your day didn't load" action={<Button onClick={() => void day.refetch()}>Retry</Button>} />
      ) : (
        // On a phone the two columns stack, so the order classes put today's meetings right after "Do now".
        <div className="flex flex-col gap-6 px-4 py-5 md:px-6 xl:grid xl:grid-cols-[minmax(0,1fr)_21rem] xl:items-start">
          <div className="contents xl:flex xl:min-w-0 xl:flex-col xl:gap-6">
            {isMe ? <MailboxNudge /> : null}
            {isMe ? <LinkedInNudge /> : null}
            {/* Leaders see the team (or inbound, or the company) here instead of a rep's weekly targets. */}
            {isMe && home !== "rep" ? <LeaderHome kind={home} /> : <MyNumbers personId={d.person.id} isMe={isMe} />}
            <Panel title="Do now" count={items.length} tone={d.counts.overdue ? "danger" : undefined}>
              <DoNow
                items={items}
                now={now}
                morningHour={morningHour}
                canAct={canAct}
                actions={actions}
                onOpenTask={(task) => setOpenId(task.id)}
                onCallTask={work.callTask}
                onTouchTask={work.touchTask}
                onCallFollowUp={(f) => callPerson(f.prospect)}
                onTouchFollowUp={(f, channel) => work.setTouch({ channel, prospect: f.prospect })}
                onMoveFollowUp={(f, at) => void moveFollowUp(f.prospect.id, f.prospect.name, at, f.due_at)}
              />
            </Panel>
            {d.first_meetings.length ? (
              <Panel title="First meetings to mark" count={d.first_meetings.length} className="order-2">
                <FirstMeetingsToMark meetings={d.first_meetings} now={now} canAct={canAct} onMarked={refreshDay} />
              </Panel>
            ) : null}
            {d.inbox.length ? (
              <Panel title="From your inbox" count={d.inbox.length} className="order-2">
                <ul className="flex flex-col divide-y divide-line-subtle rounded-lg border border-line px-3">
                  {d.inbox.map((item) => (
                    <InboxItemRow key={item.id} item={item} actions={inboxActions} now={now} />
                  ))}
                </ul>
              </Panel>
            ) : null}
            {isMe ? <MyDayCycle /> : null}
            {isMe && intentAlerts.data?.length ? (
              <Panel title="High intent" count={intentAlerts.data.length} tone="danger" className="order-2" tour="intent-panel">
                <MyHighIntent alerts={intentAlerts.data} />
              </Panel>
            ) : null}
            {d.replies.length ? (
              <Panel title="Replies waiting on you" count={d.replies.length} className="order-2">
                <Replies replies={d.replies} now={now} onCall={callPerson} />
              </Panel>
            ) : null}
            {d.new_leads.length ? (
              <Panel title="New leads to pick up" count={d.new_leads.length} className="order-2">
                <NewLeads leads={d.new_leads} now={now} onCall={callPerson} />
              </Panel>
            ) : null}
            {d.deals.length ? (
              <Panel title="Deals that need a move" count={d.deals.length} className="order-2">
                <DealsNeedingYou deals={d.deals} canAct={canAct} />
              </Panel>
            ) : null}
            {d.close_dates.length && (!isMe || closeDatesSnoozed !== weekOf(now)) ? (
              <Panel title="Close dates to fix" count={d.close_dates.length} className="order-2">
                <CloseDates deals={d.close_dates} canAct={canAct} onSnooze={() => snoozeCloseDates(weekOf(now))} />
              </Panel>
            ) : null}
          </div>
          <div className="contents xl:flex xl:min-w-0 xl:flex-col xl:gap-6">
            <Panel title="Today's meetings" count={d.meetings.length} className="order-1">
              <MeetingsToday meetings={d.meetings} now={now} canAct={canAct} />
            </Panel>
            {d.to_close.length ? (
              <Panel title="Log what happened" count={d.to_close.length} className="order-1">
                <MeetingsToClose meetings={d.to_close} now={now} canAct={canAct} />
              </Panel>
            ) : null}
            {d.to_link?.length ? (
              <Panel title="Link to an account" count={d.to_link.length} className="order-1">
                <MeetingsToLink meetings={d.to_link} now={now} canAct={canAct} />
              </Panel>
            ) : null}
            {d.suggestions.length ? (
              <Panel title="Waiting for your decision" count={d.suggestions.length} className="order-3">
                <Suggestions items={d.suggestions} now={now} personId={isMe ? undefined : d.person.id} />
              </Panel>
            ) : null}
            <Panel title="Later this week" className="order-3">
              <p className="text-sm text-fg-muted">
                {d.counts.upcoming_week ? `${d.counts.upcoming_week} more tasks and follow-ups are due before Sunday.` : "Nothing else is scheduled this week."}{" "}
                <Link to={tasksHref} className="text-accent hover:underline">
                  All tasks
                </Link>
              </p>
            </Panel>
            {d.catch_up.tasks + d.catch_up.followups ? (
              <Panel title="Catch up" count={d.catch_up.tasks + d.catch_up.followups} className="order-3">
                <CatchUpNote catchUp={d.catch_up} personId={isMe ? undefined : d.person.id} />
              </Panel>
            ) : null}
          </div>
        </div>
      )}
      {openId ? <TaskDetailSheet taskId={openId} team={team} actions={actions} onClose={() => setOpenId(null)} onCall={work.callTask} onTouch={work.touchTask} morningHour={morningHour} /> : null}
      {stepping ? <StepRunner due={steps} work={work} actions={actions} onClose={() => setStepping(false)} /> : null}
      {newTask ? <NewTaskDialog team={team} meId={me?.id} morningHour={morningHour} onClose={() => setNewTask(false)} /> : null}
      <TaskWork
        work={work}
        next={following ? { id: following.prospectId, name: following.name } : null}
        onAdvance={(prospectId) => {
          const target = queue.find((entry) => entry.prospectId === prospectId);
          if (target) dial(target);
        }}
      />
    </Page>
  );
}

export default MyDayPage;
