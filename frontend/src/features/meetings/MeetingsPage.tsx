import { keepPreviousData } from "@tanstack/react-query";
import { CalendarDays, CircleAlert, Plus } from "lucide-react";
import { useLocation } from "react-router-dom";

import { useGetDealOptions } from "@/shared/api/generated/deals/deals";
import { useGetMeetingOptions, useListMeetings } from "@/shared/api/generated/meetings/meetings";
import { useListTeamMembers } from "@/shared/api/generated/team/team";
import { humanize } from "@/shared/lib/format";
import { useNow } from "@/shared/lib/useNow";
import { usePageInRange } from "@/shared/lib/usePageInRange";
import { useMe } from "@/shared/session/me";
import { Button, EmptyState, ErrorState, IconMark, Page, PageHeader, Pagination, Skeleton, Tabs, TabsList, TabsTrigger } from "@/shared/ui";
import { PlanFilterChip } from "@/features/plan/PlanFilterChip";
import { MEETING_LISTS } from "@/features/plan/planFilter";
import { groupByDay } from "./meetingTime";
import { MeetingRow } from "./MeetingRow";
import { MeetingZonePicker } from "./MeetingZonePicker";
import { MeetingsToolbar } from "./MeetingsToolbar";
import { NewMeetingDialog } from "./NewMeetingDialog";
import { NextUpCard } from "./NextUpCard";
import { useMeetingActions } from "./useMeetingActions";
import { useMeetingZone } from "./useMeetingZone";
import { PAGE_SIZE, useMeetingListState, type View } from "./useMeetingListState";

const FIVE_MINUTES = 5 * 60_000;
const EMPTY: Record<View, { title: string; description: string }> = {
  upcoming: { title: "Nothing on the calendar", description: "Meetings from Google Calendar and tl;dv land here on their own; add one by hand with New meeting." },
  needs_outcome: { title: "All caught up", description: "Every meeting from the last two weeks has an outcome." },
  past: { title: "No past meetings yet", description: "Held, missed and cancelled meetings collect here." },
};

/** Every meeting, before and after: prep and join the upcoming ones, log what happened at the rest. */
export function MeetingsPage() {
  const now = useNow();
  const location = useLocation();
  const { data: me } = useMe();
  const { zone, chosen, browser, setZone } = useMeetingZone();
  const list = useMeetingListState();
  const { state, update } = list;
  // The rows come first; the three chips, the next-meeting card and the 24-hour notices are a second, parallel call (they take longer to work out).
  const meetings = useListMeetings({ ...list.query, part: "list" }, { query: { placeholderData: keepPreviousData, refetchInterval: 60_000 } });
  const extras = useListMeetings({ ...list.query, limit: undefined, offset: undefined, part: "summary" }, { query: { placeholderData: keepPreviousData, refetchInterval: 60_000 } });
  const { data: options } = useGetMeetingOptions({ query: { staleTime: FIVE_MINUTES } });
  const { data: dealOptions } = useGetDealOptions({ query: { staleTime: FIVE_MINUTES } });
  const { data: team } = useListTeamMembers({ query: { staleTime: FIVE_MINUTES } });
  const actions = useMeetingActions();
  const canAct = Boolean(me && !me.view_only);
  const stageLabel = (stage: string | null) => (stage ? (dealOptions?.stages.find((s) => s.id === stage)?.label ?? humanize(stage)) : null);
  const d = meetings.data;
  const x = extras.data;
  // Below one page the pagination hides, so a page past the end would be stuck empty.
  usePageInRange(meetings.isPlaceholderData ? undefined : d?.total, state.page, PAGE_SIZE, (page) => update({ page }));
  const groups = groupByDay(d?.items ?? [], now, zone);
  const empty = list.hasFilters ? { title: "No meetings match these filters", description: "Clear a filter or two to see more." } : EMPTY[state.view];

  return (
    <Page>
      <PageHeader
        icon={
          <IconMark>
            <CalendarDays />
          </IconMark>
        }
        title="Meetings"
        description="Prep before, join on time, and log what happened after."
        actions={
          <>
            <MeetingZonePicker zone={zone} chosen={chosen} browser={browser} onChange={setZone} />
            {canAct ? (
              <Button size="sm" variant="primary" onClick={() => list.setCreating(true)}>
                <Plus /> New meeting
              </Button>
            ) : null}
          </>
        }
      />
      <Tabs value={state.view} onValueChange={(view) => update({ view: view as View })}>
        <TabsList className="px-4 md:px-6">
          <TabsTrigger value="upcoming">
            Upcoming <span className="text-fg-subtle tabular-nums">{x?.counts.upcoming ?? ""}</span>
          </TabsTrigger>
          <TabsTrigger value="needs_outcome">
            Needs outcome {x?.counts.needs_outcome ? <span className="rounded-full bg-danger-soft px-1.5 text-xs text-danger tabular-nums">{x.counts.needs_outcome}</span> : null}
          </TabsTrigger>
          <TabsTrigger value="past">
            Past <span className="text-fg-subtle tabular-nums">{x?.counts.past ?? ""}</span>
          </TabsTrigger>
        </TabsList>
      </Tabs>
      <MeetingsToolbar state={state} update={update} reset={list.reset} hasFilters={list.hasFilters} options={options} team={team} />
      <div className="flex flex-col gap-4 px-4 py-4 md:px-6">
        {state.plan ? <PlanFilterChip filter={state.plan} labels={MEETING_LISTS} who={team?.find((member) => member.id === state.plan?.user)?.name} total={d?.total} points={d?.plan_points} of={d?.plan_total} hidden={d?.plan_private} onClear={() => update({ plan: null })} /> : null}
        {state.view === "upcoming" && x?.next && state.page === 0 && !list.hasFilters ? <NextUpCard meeting={x.next} now={now} zone={zone} from={location.search} /> : null}
        {x?.review_soon && state.prep !== "review" ? (
          <div className="flex flex-wrap items-center gap-2 rounded-lg border border-warning/40 bg-warning-soft px-3 py-2 text-sm">
            <CircleAlert aria-hidden className="size-4 shrink-0 text-warning" />
            <span className="flex-1 text-fg">
              {x.review_soon} client {x.review_soon === 1 ? "meeting" : "meetings"} in the next 24 hours {x.review_soon === 1 ? "has" : "have"} no account or deal, so the brief and the credit have nowhere to go.
            </span>
            <Button size="sm" onClick={() => update({ view: "upcoming", prep: "review" })}>
              Review
            </Button>
          </div>
        ) : null}
        {x?.needs_account_soon && state.hidden !== "needs_account" ? (
          <div className="flex flex-wrap items-center gap-2 rounded-lg border border-warning/40 bg-warning-soft px-3 py-2 text-sm">
            <CircleAlert aria-hidden className="size-4 shrink-0 text-warning" />
            <span className="flex-1 text-fg">
              {x.needs_account_soon} {x.needs_account_soon === 1 ? "meeting" : "meetings"} in the next 24 hours {x.needs_account_soon === 1 ? "has" : "have"} no account. Link what's a real sales meeting, so it gets a brief and counts.
            </span>
            <Button size="sm" onClick={() => update({ view: "upcoming", hidden: "needs_account" })}>
              Review
            </Button>
          </div>
        ) : null}
        {state.view === "needs_outcome" && state.hidden === "exclude" && d?.items.length ? (
          <p className="text-sm text-fg-muted">Meetings from the last two weeks with nothing logged. Mark each one, so the reports count what really happened.</p>
        ) : null}
        {meetings.isLoading ? (
          <div className="flex flex-col gap-2">
            {Array.from({ length: 6 }, (_, index) => (
              <Skeleton key={index} className="h-16" />
            ))}
          </div>
        ) : meetings.error ? (
          <ErrorState title="Meetings didn't load" action={<Button onClick={() => void meetings.refetch()}>Retry</Button>} />
        ) : !groups.length ? (
          <EmptyState
            title={empty.title}
            description={empty.description}
            action={
              list.hasFilters ? (
                <Button onClick={list.reset}>Clear filters</Button>
              ) : state.scope === "mine" && state.view === "upcoming" ? (
                <Button onClick={() => update({ scope: "team" })}>See the team's meetings</Button>
              ) : null
            }
          />
        ) : (
          groups.map((group) => (
            <section key={group.key} aria-label={group.label} className="flex flex-col gap-1.5">
              <h2 className="text-xs font-semibold tracking-wide text-fg-muted uppercase">{group.label}</h2>
              <ul className="divide-y divide-line-subtle rounded-lg border border-line">
                {group.items.map((meeting) => (
                  <MeetingRow
                    key={meeting.id}
                    meeting={meeting}
                    view={state.view}
                    now={now}
                    options={options}
                    stageLabel={stageLabel}
                    actions={actions}
                    canAct={canAct}
                    from={location.search}
                    zone={zone}
                  />
                ))}
              </ul>
            </section>
          ))
        )}
      </div>
      {d && d.total > PAGE_SIZE ? <Pagination total={d.total} limit={PAGE_SIZE} offset={state.page * PAGE_SIZE} onOffsetChange={(offset) => update({ page: Math.floor(offset / PAGE_SIZE) })} /> : null}
      {list.creating ? <NewMeetingDialog team={team} me={me} options={options} onClose={() => list.setCreating(false)} /> : null}
    </Page>
  );
}

export default MeetingsPage;
