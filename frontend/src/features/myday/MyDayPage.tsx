import { useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";

import { MyDeliverablesDue } from "@/features/events/MyDeliverablesDue";
import { NoNumber } from "@/features/calls/NoNumber";
import { NewTaskDialog } from "@/features/tasks/NewTaskDialog";
import { TaskDetailSheet } from "@/features/tasks/TaskDetailSheet";
import { TaskWork } from "@/features/tasks/TaskWork";
import type { TaskItem } from "@/shared/api/generated/model";
import { useListTeamMembers } from "@/shared/api/generated/team/team";
import { useNow } from "@/shared/lib/useNow";
import { useMe } from "@/shared/session/me";
import { usePreference } from "@/shared/session/preferences";
import { useGetMyEngageItems } from "@/shared/api/generated/linkedin-watch/linkedin-watch";
import { useGetDeliveries } from "@/shared/api/generated/outreach/outreach";
import { Button, ErrorState, NAV_TARGET, Page, SectionNav, Skeleton } from "@/shared/ui";
import { weekOf } from "./dayItems";
import { WhatWentOut } from "@/features/delivery/WhatWentOut";
import { EngageOnLinkedIn } from "./EngageOnLinkedIn";
import { LinkedInNudge } from "./LinkedInNudge";
import { DayHeader, type HeaderPrimary } from "./header/DayHeader";
import { FirstSteps } from "./header/FirstSteps";
import { HeaderAlert } from "./header/HeaderAlert";
import { ShortcutsDialog } from "./header/ShortcutsDialog";
import { HandTouchesLine } from "./header/HandTouchesLine";
import { WorkZone } from "./header/WorkZone";
import { NowCard } from "./now/NowCard";
import { nowHoldsInk, nowState, shownByNow } from "./now/nowState";
import { buildQueue, dialList, noNumberList } from "./queue/buildQueue";
import type { DayFilter } from "./queue/dayFilter";
import { itemsIn, verbCounts } from "./queue/count";
import { groupQueue } from "./queue/group";
import { Queue, type Tab } from "./queue/Queue";
import { PlanRail } from "./rail/PlanRail";
import { RailBlock } from "./rail/RailBlock";
import { SourcingRail } from "./rail/SourcingRail";
import { TodayRail } from "./rail/TodayRail";
import { daySections } from "./daySections";
import { StepRunner } from "./StepRunner";
import { InboundBlock } from "./team/InboundBlock";
import { TeamBlock } from "./team/TeamBlock";
import { useDayActions } from "./useDayActions";
import { useDayData } from "./useDayData";

const TZ = Intl.DateTimeFormat().resolvedOptions().timeZone;

function greeting(now: Date): string {
  const hour = now.getHours();
  return hour < 12 ? "Good morning" : hour < 17 ? "Good afternoon" : "Good evening";
}

function useIsPhone(): boolean {
  const query = typeof window !== "undefined" && window.matchMedia ? window.matchMedia("(max-width: 767px)") : null;
  const [phone, setPhone] = useState(Boolean(query?.matches));
  useEffect(() => {
    if (!query) return;
    const change = () => setPhone(query.matches);
    query.addEventListener("change", change);
    return () => query.removeEventListener("change", change);
  }, [query]);
  return phone;
}

/** The one place each person sees what needs them today: what's next, then one ranked list, then their plan on the side. */
export function MyDayPage() {
  const now = useNow();
  const { data: me } = useMe();
  const { data: team } = useListTeamMembers({ query: { staleTime: 5 * 60_000 } });
  const [params] = useSearchParams();
  // A link to someone's day. Inside a view-as session the session already answers whose day this is.
  const person = me?.is_admin && !me.impersonated_by ? params.get("person") : null;
  const data = useDayData(person, team?.find((member) => member.id === person)?.role);
  const { day, isMe, persona, config } = data;
  const canAct = isMe && !me?.view_only;
  const [morningHour] = usePreference("tasks.morning_hour", 9);
  const [closeDatesSnoozed, snoozeCloseDates] = usePreference<string | null>("myday.close_dates_snoozed", null);
  const [moveAsksSkipped, skipMoveAsks] = usePreference<string[]>("myday.move_asks_skipped", []);
  const [openId, setOpenId] = useState<string | null>(null);
  const [newTask, setNewTask] = useState(false);
  const [stepping, setStepping] = useState<TaskItem[] | null>(null);
  const [shortcuts, setShortcuts] = useState(false);
  const [moved, setMoved] = useState(false);
  const [asked, setAsked] = useState<{ filter: DayFilter; at: number } | null>(null);
  const [picked, setPicked] = useState<{ tab: Tab; at: number } | null>(null);
  const [queueTab] = usePreference<Tab>("myday.queue_tab", "all");
  const phone = useIsPhone();
  const { ctx, work, actions, windows, following, dial } = useDayActions({
    now,
    canAct,
    morningHour,
    onOpenTask: (task) => setOpenId(task.id),
    onOpenSteps: setStepping,
    onSkipCloseDates: () => snoozeCloseDates(weekOf(now)),
    // The latest few are plenty: a meeting whose deal has moved since never comes back.
    onSkipMoveAsk: (meetingId) => skipMoveAsks([meetingId, ...moveAsksSkipped].slice(0, 50)),
  });
  const d = day.data;

  const items = useMemo(
    () =>
      d
        ? buildQueue(
            { day: d, needsYou: data.needsYou, noCampaign: data.noCampaign, fitAccounts: data.fitAccounts, cycle: data.cycle, alerts: data.alerts, review: data.review, reviewer: data.reviewerCounts, dayReview: data.dayReview, prospectsToReview: data.prospectsToReview, closeDatesSnoozed: isMe && closeDatesSnoozed === weekOf(now), moveAsksSkipped: isMe ? moveAsksSkipped : [] },
            persona,
            now,
          )
        : [],
    [d, data.needsYou, data.fitAccounts, data.noCampaign, data.cycle, data.alerts, data.review, data.reviewerCounts, data.dayReview, data.prospectsToReview, closeDatesSnoozed, moveAsksSkipped, isMe, persona, now],
  );
  const state = useMemo(() => (d ? nowState(d, data.cycle, groupQueue(items), now) : null), [d, data.cycle, items, now]);
  const listed = useMemo(() => (state ? items.filter((item) => !shownByNow(state)(item.id)) : items), [items, state]);
  const dials = useMemo(() => dialList(items.filter((item) => item.groupKey !== "warm_followups"), now), [items, now]);
  // The calls Start calling skips for having no number, offered for Re-enrich (4 Nov 2026).
  const noNumber = useMemo(() => noNumberList(items), [items]);
  // An email can be read and sent from a task page, not from here, so "work through" leaves emails out.
  const steps = useMemo(() => items.flatMap((item) => (item.kind === "step" && item.source.step?.type !== "email" ? [item.source] : [])), [items]);

  const startCalling = () => {
    if (dials.length) dial(dials[0], dials);
  };
  const firstName = (d?.person.name ?? me?.name ?? "").split(" ")[0];
  const dealDrafts = data.review?.deal ?? 0;
  const toApprove = data.review && config.sells ? data.review.campaign + data.review.deal : null;
  const reviewTotal = (data.reviewerCounts?.research?.total ?? 0) + (data.reviewerCounts?.partner ?? 0);
  const waitingInbound = data.inbound ? data.inbound.pickup.unassigned + data.inbound.pickup.overdue : null;

  // Campaign days can be all LinkedIn steps, with nobody to dial: then the steps are the day's first job.
  const calling: HeaderPrimary | null = dials.length ? { label: `Start calling (${dials.length})`, onClick: startCalling } : steps.length ? { label: `Work through steps (${steps.length})`, onClick: () => setStepping(steps) } : null;
  const primary: HeaderPrimary | null = (() => {
    if (persona === "sdr") return calling;
    if (persona === "ae") return dealDrafts ? { label: `Review drafts (${dealDrafts})`, to: "/review-send?tab=cycle" } : calling;
    if (persona === "ops") return data.reviewer ? { label: `Review accounts (${reviewTotal})`, to: "/sales-sourcing" } : calling;
    if (persona === "sales_lead" || persona === "owner") return { label: `Day review (${data.dayReview?.deals.length ?? 0})`, to: "/day-review" };
    if (persona === "marketing_lead") return { label: `Open inbound (${waitingInbound ?? 0} waiting)`, to: "/marketing-inbound" };
    return null;
  })();

  const tasksHref = isMe ? "/tasks" : `/tasks?scope=team&assignee=${person}`;
  const catchUp = d ? d.catch_up.tasks + d.catch_up.followups : 0;
  const showPlan = data.scorecard?.sdr || data.scorecard?.ae;
  // The same two requests the cards below make, so asking again costs nothing.
  const delivered = useGetDeliveries({ tz: TZ }, { query: { enabled: isMe && config.sells } }).data?.counts;
  const engaging = useGetMyEngageItems(undefined, { query: { enabled: isMe } }).data?.engage.length ?? 0;
  const sections = useMemo(() => {
    const verbs = verbCounts(groupQueue(listed));
    return daySections(
      {
        team: Boolean(config.team && isMe),
        inbound: config.inbound === "own" && isMe ? waitingInbound : null,
        wentOut: isMe && config.sells && delivered ? { needsYou: delivered.needs_you, waiting: delivered.queued + delivered.retrying } : null,
        engage: engaging,
        verbs,
        queueTab,
        toFix: listed.filter((item) => item.kind === "to_fix" || item.kind === "fit_account" || item.kind === "no_campaign").reduce((sum, item) => sum + itemsIn(item), 0),
        meetings: d?.meetings.length ?? 0,
        plan: Boolean(showPlan),
        sourcing: !showPlan && Boolean(data.reviewer),
        catchUp,
        foldedTeam: Boolean(data.seesTeam && !config.team),
      },
      {
        pickTab: (tab) => setPicked({ tab, at: Date.now() }),
        showFixes: () => {
          setPicked({ tab: "do", at: Date.now() });
          // After the Do tab has been drawn.
          window.setTimeout(() => {
            const row = document.querySelector<HTMLElement>('[data-queue-id^="to_fix:"], [data-queue-id^="fit_account:"], [data-queue-id^="no_campaign:"]');
            if (!row) return;
            row.style.scrollMarginTop = "3.5rem";
            row.scrollIntoView?.({ behavior: "smooth", block: "start" });
          }, 60);
          return "handled";
        },
      },
    );
  }, [config, isMe, waitingInbound, delivered, engaging, listed, queueTab, d?.meetings.length, showPlan, data.reviewer, data.seesTeam, catchUp]);

  return (
    <Page>
      <div className="mx-auto flex w-full max-w-[1240px] flex-col gap-5 px-4 py-5 max-md:pb-20 md:px-6">
        <DayHeader
          title={isMe ? `${greeting(now)}, ${firstName}` : `${d?.person.name ?? "Their"}'s day`}
          date={now.toLocaleDateString(undefined, { weekday: "short", day: "numeric", month: "short" })}
          counts={{ overdue: d?.counts.overdue ?? 0, today: d?.counts.due_today ?? 0, meetings: d?.counts.meetings ?? 0, toApprove }}
          primary={primary}
          dialCount={dials.length}
          stepCount={steps.length}
          tasksHref={tasksHref}
          canAct={canAct}
          alert={<HeaderAlert meId={me?.id} />}
          onFilter={(filter) => setAsked({ filter, at: Date.now() })}
          onNewTask={() => setNewTask(true)}
          onSteps={() => setStepping(steps)}
          onDial={startCalling}
          onShortcuts={() => setShortcuts(true)}
        />
        {isMe ? <WorkZone /> : null}
        {isMe && canAct ? <HandTouchesLine count={data.review?.hand ?? 0} /> : null}
        <SectionNav sections={sections} />
        {canAct ? <NoNumber people={noNumber} onFound={() => void day.refetch()} /> : null}
        {day.isLoading || !me ? (
          <div className="flex flex-col gap-4">
            <Skeleton className="h-28" />
            <Skeleton className="h-96" />
          </div>
        ) : day.error || !d || !state ? (
          <ErrorState title="Your day didn't load" action={<Button onClick={() => void day.refetch()}>Retry</Button>} />
        ) : (
          // On a narrow screen these stack in reading order; from xl the rail sits on the right, beside all of them.
          <div className="grid min-w-0 grid-cols-1 gap-x-8 gap-y-6 xl:grid-cols-[minmax(0,1fr)_20rem] xl:grid-rows-[auto_auto_auto_1fr]">
            {canAct ? (
              <div className="min-w-0 empty:hidden xl:col-start-1">
                <FirstSteps meId={me?.id} runsCampaigns={persona === "sdr" || persona === "ae"} />
              </div>
            ) : null}
            <div className="min-w-0 xl:col-start-1">
              <NowCard state={state} ink={canAct && !moved && !phone && nowHoldsInk(state)} ctx={ctx} />
            </div>
            <aside className="flex min-w-0 flex-col gap-3 xl:col-start-2 xl:row-span-4 xl:row-start-1 xl:gap-8">
              <TodayRail meetings={d.meetings} briefs={data.cycle?.briefs ?? []} upcomingWeek={d.counts.upcoming_week} tasksHref={tasksHref} now={now} onOpen={ctx.openBrief} />
              {showPlan ? <PlanRail card={data.scorecard} isMe={isMe} /> : null}
              {!showPlan && data.reviewer ? <SourcingRail motions={data.motions} /> : null}
              {catchUp ? (
                <RailBlock id="myday-catch-up" label="Catch up" summary={`${catchUp} older ${catchUp === 1 ? "item" : "items"}`}>
                  <Link to={isMe ? "/tasks?due=overdue" : `/tasks?scope=team&assignee=${person}&due=overdue`} className="text-sm text-fg-muted hover:text-fg hover:underline">
                    {catchUp} older {catchUp === 1 ? "item" : "items"} →
                  </Link>
                </RailBlock>
              ) : null}
            </aside>
            {config.team && isMe ? (
              <div id="myday-team" className={`min-w-0 xl:col-start-1 ${NAV_TARGET}`}>
                <TeamBlock attainment={data.attainment} review={data.dayReview} team={team} canAct={canAct} inboundWaiting={config.inbound === "line" ? waitingInbound : null} now={now} />
              </div>
            ) : null}
            {config.inbound === "own" && isMe ? (
              <div id="myday-inbound" className={`min-w-0 xl:col-start-1 ${NAV_TARGET}`}>
                <InboundBlock summary={data.inbound} canAssign={persona === "marketing_lead"} />
              </div>
            ) : null}
            <div className="flex min-w-0 flex-col gap-4 xl:col-start-1">
              {isMe ? <LinkedInNudge /> : null}
              {isMe && config.sells ? <WhatWentOut /> : null}
              {isMe ? (
                <div id="myday-engage" className={`flex flex-col gap-4 empty:hidden ${NAV_TARGET}`}>
                  <EngageOnLinkedIn />
                </div>
              ) : null}
              {isMe ? <MyDeliverablesDue workspace="sales" /> : null}
              <Queue
                items={listed}
                ctx={ctx}
                tasksHref={tasksHref}
                nowHoldsInk={phone || nowHoldsInk(state)}
                upNext={!phone && state.kind === "next" ? state.entry : null}
                asked={asked}
                pick={picked}
                everything={items}
                moved={moved && !phone}
                onMoved={() => setMoved(true)}
                onHelp={() => setShortcuts(true)}
              />
              {data.seesTeam && !config.team ? (
                <details id="myday-folded-team" className={`mt-6 min-w-0 ${NAV_TARGET}`}>
                  <summary className="cursor-pointer text-xs font-medium tracking-wide text-fg-subtle uppercase">The team</summary>
                  <div className="mt-3">
                    <TeamBlock attainment={data.attainment} review={data.dayReview} team={team} canAct={canAct} now={now} />
                  </div>
                </details>
              ) : null}
            </div>
          </div>
        )}
      </div>
      {windows}
      {openId ? <TaskDetailSheet taskId={openId} team={team} actions={actions} onClose={() => setOpenId(null)} onCall={work.callTask} onTouch={work.touchTask} morningHour={morningHour} /> : null}
      {stepping ? <StepRunner due={stepping} work={work} actions={actions} onClose={() => setStepping(null)} /> : null}
      {newTask ? <NewTaskDialog team={team} meId={me?.id} morningHour={morningHour} onClose={() => setNewTask(false)} /> : null}
      {shortcuts ? <ShortcutsDialog onClose={() => setShortcuts(false)} /> : null}
      <TaskWork
        work={work}
        next={following ? { id: following.prospectId, name: following.name } : null}
        onAdvance={(prospectId) => {
          const target = dials.find((entry) => entry.prospectId === prospectId);
          if (target) dial(target, dials);
        }}
      />
    </Page>
  );
}

export default MyDayPage;
