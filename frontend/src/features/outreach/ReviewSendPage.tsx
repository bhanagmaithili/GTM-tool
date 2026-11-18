import { Link, useSearchParams } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { ClipboardCheck } from "lucide-react";
import { useCallback, useEffect, useMemo, useState, type ReactNode } from "react";

import { LeadNudges } from "./LeadNudges";
import { DealCycleTab } from "@/features/dealcycle/DealCycleTab";
import { useWatchtowerGate } from "@/features/reach/WatchtowerUpdate";
import { theirClock } from "@/shared/lib/zones";
import { TaskWork } from "@/features/tasks/TaskWork";
import { useTaskWork } from "@/features/tasks/useTaskWork";
import { useGetDealCycleCount } from "@/shared/api/generated/deal-cycle/deal-cycle";
import type { DraftCard, ReviewPage } from "@/shared/api/generated/model";
import { bulkApproveOutreachDrafts, getGetReviewCountQueryKey, getGetReviewPageQueryKey, sendOutreachStepsNow, useGetReviewPage } from "@/shared/api/generated/outreach/outreach";
import { useListTeamMembers } from "@/shared/api/generated/team/team";
import { isApiError } from "@/shared/api/http";
import { formatNumber } from "@/shared/lib/format";
import { Button, EmptyState, ErrorState, IconMark, NAV_TARGET, Page, PageHeader, SectionNav, Segmented, Select, Skeleton, Tag, toast } from "@/shared/ui";
import { CampaignStarts, FinishedCampaigns } from "./CampaignStarts";
import { DraftRow } from "./DraftRow";
import { FitAccounts } from "./FitAccounts";
import { PausedCampaigns } from "./PausedCampaigns";
import { FitmentReview, personalPauses, waitingForReview } from "./FitmentReview";
import { Anchor } from "./ReviewAnchor";
import { PersonLink } from "./PersonLink";
import { reviewSections } from "./reviewSections";
import { ReplyDecisions } from "./ReplyDecisions";
import { clockLine, reviewPollInterval } from "./linkedinProgress";
import { SendBackAll } from "./SendBackAll";
import { leftIn, nextAfter, workOrder } from "./reviewOrder";
import { useJustConfirmed } from "./useJustConfirmed";
import { useScrollToHash } from "./useScrollToHash";
import { LinkedInSuggestions, useSuggestionCount } from "./LinkedInSuggestions";
import { WaitingHeldList, WaitingSummaryLine, WaitingUpcoming } from "./WaitingHeldList";

const TZ = Intl.DateTimeFormat().resolvedOptions().timeZone;

function Section({ id, title, count, hint, tour, action, children }: { id: string; title: string; count: number; hint?: string; tour?: string; action?: ReactNode; children: ReactNode }) {
  if (!count) return null;
  return (
    <section id={id} aria-label={title} className={`flex flex-col gap-2 ${NAV_TARGET}`} data-tour={tour}>
      <h2 className="flex flex-wrap items-center gap-2 text-sm font-semibold text-fg">
        {title} <Tag className="tabular-nums">{formatNumber(count)}</Tag>
        {hint ? <span className="text-xs font-normal text-fg-muted">{hint}</span> : null}
        {action}
      </h2>
      <ul className="divide-y divide-line-subtle rounded-lg border border-line">{children}</ul>
    </section>
  );
}
/** Every step of a rep's campaigns that needs them: read it, change it, approve it. Nothing goes without this. */
// What you can act on, and apart from it your SDR's drafts you're copied on (spec 52).
const cycleLabel = (count: number, toAcknowledge: number) => {
  const parts = [count ? `${count}` : null, toAcknowledge ? `${toAcknowledge} to acknowledge` : null].filter(Boolean);
  return parts.length ? `Deal cycle (${parts.join(", ")})` : "Deal cycle";
};

// Every card a LinkedIn step can be waiting on: approved ones and those waiting for Watchtower, and anything still in the work lists.
const onLinkedIn = (data: ReviewPage | undefined): DraftCard[] => (data ? [...(data.approved ?? []), ...(data.waiting_for_watchtower ?? []), ...(data.needs_you ?? []), ...(data.due_today ?? []), ...(data.overdue ?? [])] : []);

export default function ReviewSendPage() {
  const queryClient = useQueryClient();
  const [params, setParams] = useSearchParams();
  const tab = params.get("tab") === "cycle" ? "cycle" : "prospecting";
  const setTab = (next: "cycle" | "prospecting") => setParams(next === "cycle" ? { tab: "cycle" } : {}, { replace: true });
  const cycleCount = useGetDealCycleCount({ query: { refetchInterval: 60_000 } });
  // A link to someone's draft opens it, ready to read. A rep still approves it.
  const linked = params.get("draft");
  const [repId, setRepId] = useState<string | undefined>(params.get("rep") ?? undefined);
  const confirmCount = useSuggestionCount() * Number(!repId); // the rep's own "Is this them?" questions: not shown while looking at someone else's page
  // Every few seconds while a LinkedIn step waits for Watchtower to confirm it, otherwise as before.
  const query = useGetReviewPage({ tz: TZ, rep_id: repId }, { query: { refetchInterval: (state) => reviewPollInterval(state.state.data) } });
  const data = query.data;
  useScrollToHash(Boolean(data));
  const { data: team } = useListTeamMembers({ query: { enabled: Boolean(data?.can_choose_rep), staleTime: 5 * 60_000 } });
  const work = useTaskWork();
  const watchtower = useWatchtowerGate();
  const [open, setOpen] = useState<string | null>(linked);
  const [selected, setSelected] = useState<Set<string>>(new Set());

  const refresh = useCallback(() => {
    void queryClient.invalidateQueries({ queryKey: getGetReviewPageQueryKey({ tz: TZ, rep_id: repId }) });
    void queryClient.invalidateQueries({ queryKey: getGetReviewCountQueryKey({ tz: TZ }) });
  }, [queryClient, repId]);

  const justConfirmed = useJustConfirmed(useMemo(() => onLinkedIn(data), [data]));
  const workable = useMemo(() => workOrder(data), [data]);
  const cards = useMemo(() => new Map(workable.map((card) => [card.id, card])), [workable]);
  // A card that's been dealt with leaves the page, and its tick goes with it.
  useEffect(() => {
    setSelected((current) => {
      const kept = [...current].filter((id) => cards.has(id));
      return kept.length === current.size ? current : new Set(kept);
    });
  }, [cards]);

  // Done here this visit: skipped as the next one while the page catches up, and counted at the end of the list.
  const [done, setDone] = useState<ReadonlySet<string>>(new Set());
  const [through, setThrough] = useState(false);
  // The card whose call is open, so Save & next knows where it is in the list.
  const [calling, setCalling] = useState<string | null>(null);
  const next = useCallback(
    (after: string) => {
      const handled = new Set(done).add(after);
      setDone(handled);
      const following = nextAfter(workable, after, handled);
      setOpen(following?.id ?? null);
      setThrough(!following);
      refresh();
      return following;
    },
    [done, refresh, workable],
  );
  const call = (card: DraftCard, dial: boolean) => {
    setCalling(card.id);
    setOpen(card.id);
    work.setCall({ prospectId: card.contact.id, phone: card.contact.phone, cadenceTaskId: card.task_id ?? undefined, dialOnOpen: dial });
  };
  // Rakesh, 4 Nov (53.5 A): a call that's next opens ready, and dials only on Call.
  const afterCall = calling ? nextAfter(workable, calling, done) : null;
  const advanceFromCall = () => {
    if (!calling) return;
    const following = next(calling);
    if (following?.channel === "call_task") call(following, false);
    else {
      setCalling(null);
      work.setCall(null);
    }
  };
  const left = leftIn(workable, done);

  const tick = (card: DraftCard, on: boolean) => {
    setSelected((current) => {
      const chosen = [...current].filter((id) => cards.get(id)?.channel === card.channel);
      return new Set(on ? [...chosen, card.id] : chosen.filter((id) => id !== card.id));
    });
  };

  const bulk = async () => {
    if (!watchtower.pass()) return;
    try {
      const result = await bulkApproveOutreachDrafts({ ids: [...selected] });
      toast.success(`${formatNumber(result.approved)} approved`, { description: result.skipped.length ? `${result.skipped.length} left: ${result.skipped[0].reason}` : undefined });
      setSelected(new Set());
      refresh();
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "They weren't approved");
    }
  };

  // At most 20 at a time, and still a minute apart (spec 43.1). It asks once if any of them is after hours there.
  const emailsPicked = [...selected].map((id) => cards.get(id)).filter((card): card is DraftCard => card?.channel === "email");
  const bulkNow = async () => {
    if (!watchtower.pass()) return;
    const late = emailsPicked.filter((card) => theirClock(card.contact.timezone)?.afterHours);
    if (late.length && !window.confirm(`${late.length} of them ${late.length === 1 ? "is" : "are"} after hours where they are. Send now anyway?`)) return;
    try {
      const result = await sendOutreachStepsNow({ ids: emailsPicked.map((card) => card.id), after_hours_ok: true });
      toast.success(`${formatNumber(result.going.length)} going now, a minute apart`, { description: result.skipped.length ? `${result.skipped.length} didn't: ${result.skipped[0].reason}` : undefined });
      setSelected(new Set());
      refresh();
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "They didn't go");
    }
  };
  const row = (card: DraftCard, readOnly = false, tour?: string) => (
    <DraftRow
      key={card.id}
      tour={tour}
      card={card}
      open={open === card.id}
      focused={linked === card.id}
      selected={selected.has(card.id)}
      readOnly={readOnly}
      onToggle={() => {
        setThrough(false);
        setOpen((current) => (current === card.id ? null : card.id));
      }}
      onTick={(on) => tick(card, on)}
      onDone={() => next(card.id)}
      onChanged={refresh}
      watchtowerOn={data?.watchtower_on}
      watchtowerSends={data?.watchtower_sends}
      verifyMarkSent={data?.verify_mark_sent}
      onCall={() => call(card, true)}
    />
  );
  const nothing = data && !data.reply_decisions.length && !personalPauses(data.paused).length && !waitingForReview(data.paused, data.holds ?? []) && !data.starts.length && !data.finished.length && !data.replies.length && !data.due_today.length && !data.overdue.length && !data.approved.length && !data.upcoming.length && !data.sent_today.length && !confirmCount;
  return (
    <Page>
      <PageHeader
        icon={<IconMark><ClipboardCheck /></IconMark>}
        title="Review & send"
        description="Every campaign step that needs you. Nothing goes without your click."
        actions={
          data?.can_choose_rep ? (
            <Select aria-label="Whose steps" value={repId ?? ""} onChange={(event) => setRepId(event.target.value || undefined)} className="h-8 w-44">
              <option value="">My steps</option>
              {(team ?? []).map((person) => (
                <option key={person.id} value={person.id}>
                  {person.name}
                </option>
              ))}
            </Select>
          ) : null
        }
      />
      <div className="flex flex-col gap-5 px-4 pt-4 pb-24 md:px-6">{repId ? null : <LeadNudges />}
        <span data-tour="review-tabs">
          <Segmented label="Which drafts" value={tab} onChange={setTab} options={[{ value: "prospecting", label: "Prospecting" }, { value: "cycle", label: cycleLabel(cycleCount.data?.count ?? 0, cycleCount.data?.to_acknowledge ?? 0) }]} />
        </span>
        {data && tab !== "cycle" ? <SectionNav sections={reviewSections(data, confirmCount)} /> : null}
        {tab === "cycle" ? <DealCycleTab repId={repId} onOpenProspecting={() => setTab("prospecting")} /> : null}
        {tab === "cycle" ? null : query.isLoading ? <Skeleton className="h-64" /> : null}
        {tab === "cycle" ? null : query.error ? <ErrorState title="Review & send didn't load" action={<Button onClick={() => void query.refetch()}>Try again</Button>} /> : null}
        {tab === "cycle" ? null : nothing ? <EmptyState title="Nothing waiting" description="Campaign steps land here as they come due, and a task appears here when an account's assigned to you." /> : null}
        {data && tab !== "cycle" ? (
          <>
            {data.inbox_note ? (
              <p className="rounded-md border border-line bg-surface-overlay px-3 py-2 text-sm text-fg">
                {data.inbox_note}{" "}
                <Link to="/settings/inboxes" className="text-accent hover:underline">
                  Open it
                </Link>
              </p>
            ) : null}
            <Anchor id="review-decisions"><ReplyDecisions decisions={data.reply_decisions} onChanged={refresh} /></Anchor>
            <Anchor id="review-starts"><CampaignStarts starts={data.starts} waiting={data.starts_waiting} onChanged={refresh} /></Anchor>
            <Anchor id="review-fit"><FitAccounts accounts={data.fit_accounts ?? []} onChanged={refresh} /></Anchor>
            <WaitingSummaryLine summary={data.waiting_summary} waiting={data.waiting_for_room} />
            <WaitingHeldList held={data.waiting_held} onChanged={refresh} />
            {through && done.size ? (
              <p role="status" className="rounded-md border border-line bg-surface-overlay px-3 py-2 text-sm text-fg">
                You&apos;re through this list: {formatNumber(done.size)} done, {formatNumber(left)} left.
                {cycleCount.data?.count ? (
                  <>
                    {" "}
                    <button type="button" className="text-accent hover:underline" onClick={() => setTab("cycle")}>
                      Open the Deal cycle tab ({formatNumber(cycleCount.data.count)})
                    </button>
                  </>
                ) : null}
              </p>
            ) : null}
            {justConfirmed.length ? (
              <section aria-label="Confirmed" className="flex flex-col gap-1 rounded-md bg-success-soft px-3 py-2 text-sm">
                {justConfirmed.map((card) => (
                  <p key={card.id} className="text-fg">
                    <span className="font-medium text-success">Confirmed ✓</span> <PersonLink id={card.contact.id} name={card.contact.name} linkedinUrl={card.contact.linkedin_url} />: {clockLine(card)}
                  </p>
                ))}
              </section>
            ) : null}
            <Section id="review-needs-you-section" title="Needs you" count={data.needs_you?.length ?? 0} hint="These can't go without you." tour="review-needs-you">
              {data.needs_you?.map((card) => row(card))}
            </Section>
            <Section id="review-replies-section" title="Replies to answer" count={data.replies.length} tour="review-replies">
              {data.replies.map((card, index) => row(card, false, `reply-row-${index}`))}
            </Section>
            <Section id="review-due-today-section" title="Due today" count={data.due_today.length} tour="review-due-today">
              {data.due_today.map((card, index) => row(card, false, `draft-row-${index}`))}
            </Section>
            <Section id="review-overdue-section" title="Overdue" count={data.overdue.length}>
              {data.overdue.map((card) => row(card))}
            </Section>
            <Anchor id="review-finished"><FinishedCampaigns finished={data.finished} onChanged={refresh} /></Anchor>
            <Section id="review-approved-section" title="Approved" count={data.approved.length} hint="They can be cancelled until they go." tour="review-approved">
              {data.approved.map((card) => row(card))}
            </Section>
            <Section id="review-watchtower-section" title="To send on LinkedIn" count={(data.waiting_for_watchtower?.length ?? 0) + confirmCount} hint="Open each one on LinkedIn and send it yourself, then press Mark sent. Watchtower checks that it went." tour="review-watchtower" action={data.waiting_for_watchtower?.length ? <SendBackAll count={data.waiting_for_watchtower.length} /> : null}>
              {repId ? null : <LinkedInSuggestions onAnswered={refresh} />}
              {data.waiting_for_watchtower?.map((card) => row(card))}
            </Section>
            <Section id="review-upcoming-section" title="Upcoming" count={data.upcoming.length + (data.starting_later?.length ?? 0)}>
              {data.upcoming.map((card) => row(card, true))}<WaitingUpcoming later={data.starting_later} onChanged={refresh} />
            </Section>
            <Section id="review-sent-today-section" title="Sent today" count={data.sent_today.length}>
              {data.sent_today.map((card) => row(card, true))}
            </Section>
            <Anchor id="review-paused"><PausedCampaigns paused={personalPauses(data.paused)} onChanged={refresh} /></Anchor>
            <FitmentReview paused={data.paused} holds={data.holds ?? []} onChanged={refresh} />
          </>
        ) : null}
      </div>
      {selected.size ? (
        <div role="toolbar" aria-label="Bulk actions" className="fixed bottom-5 left-1/2 z-[250] flex max-w-[calc(100vw-1.5rem)] -translate-x-1/2 items-center gap-1 rounded-lg border border-line bg-surface-raised px-2 py-1.5 text-sm shadow-card">
          <span className="mr-1.5 font-medium whitespace-nowrap tabular-nums">{selected.size} selected</span>
          <Button size="sm" variant="primary" onClick={() => void bulk()}>
            Approve
          </Button>
          {emailsPicked.length && emailsPicked.length <= 20 ? (
            <Button size="sm" onClick={() => void bulkNow()}>
              Send selected now
            </Button>
          ) : null}
          <Button size="sm" variant="ghost" onClick={() => setSelected(new Set())}>
            Clear
          </Button>
        </div>
      ) : null}
      <TaskWork
        work={{
          ...work,
          setCall: (target) => {
            work.setCall(target);
            if (!target) {
              setCalling(null);
              refresh();
            }
          },
        }}
        next={calling ? (afterCall ? { id: afterCall.id, name: afterCall.contact.name, label: afterCall.channel === "call_task" ? `Save & call ${afterCall.contact.name.split(" ")[0]}` : "Save & next" } : { id: "", name: "", label: "Save & next" }) : null}
        onAdvance={advanceFromCall}
      />
      {watchtower.notice}
    </Page>
  );
}
