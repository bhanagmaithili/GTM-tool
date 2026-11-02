import { useMutation } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useLocation, useNavigate, useParams, useSearchParams } from "react-router-dom";

import { AccountTimeline } from "@/features/accounts/AccountTimeline";
import { useGetDealOptions } from "@/shared/api/generated/deals/deals";
import { useGetMeeting, useGetMeetingOptions } from "@/shared/api/generated/meetings/meetings";
import type { MeetingDetail } from "@/shared/api/generated/model";
import { useListTeamMembers } from "@/shared/api/generated/team/team";
import { isApiError } from "@/shared/api/http";
import { deleteMeeting } from "@/shared/api/legacyMeetings";
import { humanize } from "@/shared/lib/format";
import { useNow } from "@/shared/lib/useNow";
import { useCan, useMe } from "@/shared/session/me";
import { Button, Dialog, EmptyState, ErrorState, Page, Skeleton, Tabs, TabsContent, TabsList, TabsTrigger, toast } from "@/shared/ui";
import { LinkRecordsDialog } from "./LinkRecordsDialog";
import { MeetingAttendees } from "./MeetingAttendees";
import { MeetingDetailsPanel } from "./MeetingDetailsPanel";
import { MeetingHeader } from "./MeetingHeader";
import { MeetingOutcome } from "./MeetingOutcome";
import { MeetingPrep } from "./MeetingPrep";
import { MeetingResearch } from "./MeetingResearch";
import { phaseOf } from "./meetingTime";
import { errorText, useMeetingActions, useRefreshMeetings } from "./useMeetingActions";

const TABS = ["prep", "attendees", "research", "outcome", "activity"] as const;
type Tab = (typeof TABS)[number];
const FIVE_MINUTES = 5 * 60_000;

/** Back to the list with its filters, or to wherever the rep came from (My day, a deal). */
function backFrom(state: unknown): { to: string; label: string } {
  const { from, backTo, backLabel } = (state ?? {}) as { from?: unknown; backTo?: unknown; backLabel?: unknown };
  if (typeof backTo === "string" && backTo.startsWith("/") && !backTo.startsWith("//")) return { to: backTo, label: typeof backLabel === "string" ? backLabel : "Back" };
  return { to: `/meetings${typeof from === "string" && from.startsWith("?") ? from : ""}`, label: "Meetings" };
}

function MeetingRecord({ meeting: m }: { meeting: MeetingDetail }) {
  const now = useNow();
  const location = useLocation();
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const { data: me } = useMe();
  const { data: options } = useGetMeetingOptions({ query: { staleTime: FIVE_MINUTES } });
  const { data: dealOptions } = useGetDealOptions({ query: { staleTime: FIVE_MINUTES } });
  const { data: team } = useListTeamMembers({ query: { staleTime: FIVE_MINUTES } });
  const actions = useMeetingActions();
  const refresh = useRefreshMeetings();
  // ?link=1 comes from a prompt to link it: My day, or the Needs an account list.
  const [linking, setLinking] = useState(params.get("link") === "1");
  const [deleting, setDeleting] = useState(false);
  const [outcomeFocus, setOutcomeFocus] = useState(0);
  // The whole team works every meeting; view-as is read-only. The fallback prep needs its own permission.
  const canEdit = Boolean(me && !me.impersonated_by);
  const canIntel = useCan("run_pre_meeting_intel") && canEdit;
  const back = backFrom(location.state);
  const stageLabel = m.deal?.stage ? (dealOptions?.stages.find((s) => s.id === m.deal?.stage)?.label ?? humanize(m.deal.stage)) : null;

  const happened = m.status !== "scheduled" || phaseOf(m.scheduled_at, now) === "ended";
  const tabParam = params.get("tab");
  const tab: Tab = TABS.includes(tabParam as Tab) ? (tabParam as Tab) : happened ? "outcome" : "prep";
  const openTab = (next: string) =>
    setParams(
      (current) => {
        const copy = new URLSearchParams(current);
        copy.set("tab", next);
        return copy;
      },
      { replace: true, state: location.state },
    );
  const remove = useMutation({
    mutationFn: () => deleteMeeting(m.id),
    onSuccess: () => {
      refresh();
      toast.success("Meeting deleted");
      navigate(back.to);
    },
    onError: (error) => toast.error(errorText(error, "The meeting wasn't deleted")),
  });
  const synced = m.source === "google_calendar" || m.source === "tldv";

  return (
    <Page>
      <MeetingHeader
        meeting={m}
        options={options}
        actions={actions}
        canEdit={canEdit}
        now={now}
        back={back}
        stageLabel={stageLabel}
        // Once a meeting has ended the Outcome tab is already open, so the button brings the choices to the person, not just the tab.
        onOutcome={() => {
          openTab("outcome");
          setOutcomeFocus((n) => n + 1);
        }}
        onLink={() => setLinking(true)}
        onDelete={() => setDeleting(true)}
      />
      <div className="flex flex-1 flex-col lg:flex-row">
        <div className="min-w-0 flex-1 px-4 md:px-6">
          <Tabs value={tab} onValueChange={openTab}>
            <TabsList className="-mx-4 px-4 md:-mx-6 md:px-6">
              <TabsTrigger value="prep">Prep</TabsTrigger>
              <TabsTrigger value="attendees">
                Attendees <span className="text-fg-subtle tabular-nums">{m.external_count || ""}</span>
              </TabsTrigger>
              <TabsTrigger value="research">Research</TabsTrigger>
              <TabsTrigger value="outcome">Outcome</TabsTrigger>
              {m.account ? <TabsTrigger value="activity">Account activity</TabsTrigger> : null}
            </TabsList>
            <TabsContent value="prep">
              <MeetingPrep meeting={m} options={options} canEdit={canEdit} canIntel={canIntel} now={now} onLink={() => setLinking(true)} onAttendees={() => openTab("attendees")} />
            </TabsContent>
            <TabsContent value="attendees">
              <MeetingAttendees meeting={m} actions={actions} canEdit={canEdit} />
            </TabsContent>
            <TabsContent value="research">
              <MeetingResearch meeting={m} />
            </TabsContent>
            <TabsContent value="outcome">
              <MeetingOutcome meeting={m} options={options} actions={actions} canEdit={canEdit} now={now} team={team} meId={me?.id} focusSignal={outcomeFocus} />
            </TabsContent>
            {m.account ? (
              <TabsContent value="activity" className="py-5">
                <AccountTimeline accountId={m.account.id} />
              </TabsContent>
            ) : null}
          </Tabs>
        </div>
        <aside aria-label="Meeting details" className="w-full shrink-0 border-t border-line lg:w-[20rem] lg:border-t-0 lg:border-l">
          <MeetingDetailsPanel meeting={m} options={options} actions={actions} canEdit={canEdit} now={now} stageLabel={stageLabel} onLink={() => setLinking(true)} />
        </aside>
      </div>
      {linking && canEdit ? <LinkRecordsDialog meeting={m} actions={actions} onClose={() => setLinking(false)} /> : null}
      <Dialog
        open={deleting}
        onOpenChange={setDeleting}
        title="Delete this meeting?"
        description={synced ? "It comes back with the next sync unless it's removed from the calendar or tl;dv. To say it didn't happen, mark it cancelled instead." : "It can't be restored."}
        footer={
          <>
            <Button onClick={() => setDeleting(false)}>Cancel</Button>
            <Button variant="danger" loading={remove.isPending} onClick={() => remove.mutate()}>
              Delete meeting
            </Button>
          </>
        }
      >
        <p className="text-sm text-fg-muted">{m.title}</p>
      </Dialog>
    </Page>
  );
}

export function MeetingRecordPage() {
  const { id = "" } = useParams();
  const meeting = useGetMeeting(id, { query: { refetchInterval: 60_000 } });
  if (meeting.isLoading) {
    return (
      <Page className="gap-4 p-4 md:p-6">
        <Skeleton className="h-4 w-40" />
        <Skeleton className="h-7 w-96" />
        <Skeleton className="h-64" />
      </Page>
    );
  }
  if (meeting.error || !meeting.data) {
    const missing = isApiError(meeting.error) && meeting.error.status === 404;
    return (
      <Page className="justify-center">
        {missing ? (
          <EmptyState
            title="Meeting not found"
            description="It may have been deleted."
            action={
              <Button asChild>
                <Link to="/meetings">Back to meetings</Link>
              </Button>
            }
          />
        ) : (
          <ErrorState title="Couldn't load this meeting" action={<Button onClick={() => void meeting.refetch()}>Try again</Button>} />
        )}
      </Page>
    );
  }
  return <MeetingRecord key={meeting.data.id} meeting={meeting.data} />;
}

export default MeetingRecordPage;
