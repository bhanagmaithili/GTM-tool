import { useState } from "react";
import { Link, useLocation, useParams, useSearchParams } from "react-router-dom";

import type { MeRead, ProspectDetail, ProspectOptions, TeamMember } from "@/shared/api/generated/model";
import { useGetProspect, useGetProspectOptions } from "@/shared/api/generated/prospects/prospects";
import { useListTeamMembers } from "@/shared/api/generated/team/team";
import { isApiError } from "@/shared/api/http";
import { useNow } from "@/shared/lib/useNow";
import { useCan, useMe } from "@/shared/session/me";
import { Button, Dialog, EmptyState, ErrorState, Page, Skeleton, Tabs, TabsContent, TabsList, TabsTrigger } from "@/shared/ui";
import { accountsPersona, usesReviewerViews } from "@/features/accounts/persona";
import { CallScreen, type CallTarget } from "@/features/calls/CallScreen";
import { EnrollDialog } from "@/features/sequences/EnrollDialog";
import { useReach } from "@/features/reach/reach";
import { LogTouchDialog, type TouchChannel } from "@/features/sequences/LogTouchDialog";
import { RecordTasks } from "@/features/tasks/RecordTasks";
import { canAskForContacts, canAssignProspect, canDeleteProspect, canEditProspect, canEditProspectContact, canLogCall, canReview, isRep } from "./access";
import { ActivityTab } from "./ActivityTab";
import { AskForContacts } from "./AskForContacts";
import { ConvertToDeal } from "./ConvertToDeal";
import { useProspectActions } from "./useProspectActions";
import { OutreachTab } from "./OutreachTab";
import { ProspectDetailsPanel } from "./ProspectDetailsPanel";
import { ProspectHeader } from "./ProspectHeader";
import { ProspectOverview } from "./ProspectOverview";
import { tabOf } from "./prospectTabs";
import { ProspectStatusDialog } from "./ProspectStatusDialog";
import { HistorySheet } from "./sheets/HistorySheet";
import { useProspectPatch } from "./useProspectPatch";

interface Back {
  to: string;
  label: string;
}

/** Where the breadcrumb goes: the list (with its filters) or the record the rep came from. */
function backFrom(state: unknown): Back {
  const { from, backTo, backLabel } = (state ?? {}) as { from?: unknown; backTo?: unknown; backLabel?: unknown };
  if (typeof backTo === "string" && backTo.startsWith("/") && !backTo.startsWith("//")) {
    return { to: backTo, label: typeof backLabel === "string" ? backLabel : "Back" };
  }
  const query = typeof from === "string" && (from === "" || from.startsWith("?")) ? from : "";
  return { to: `/prospects${query}`, label: "Prospects" };
}
const FIVE_MINUTES = 5 * 60_000;

interface RecordProps {
  prospect: ProspectDetail;
  options: ProspectOptions | undefined;
  team: TeamMember[] | undefined;
  me: MeRead | undefined;
  back: Back;
}

function ProspectRecord({ prospect, options, team, me, back }: RecordProps) {
  const location = useLocation();
  const now = useNow();
  const [params, setParams] = useSearchParams();
  const [changingStatus, setChangingStatus] = useState(false);
  const [asking, setAsking] = useState(false);
  const [call, setCall] = useState<CallTarget | null>(null);
  const [touch, setTouch] = useState<{ channel: TouchChannel; taskId?: string; initial?: string } | null>(null);
  const [converting, setConverting] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [enrolling, setEnrolling] = useState(false);
  const [historyOpen, setHistoryOpen] = useState(() => params.get("tab") === "history");
  const reach = useReach();
  const doStep = (channel: TouchChannel, taskId: string, initial?: string) =>
    channel === "linkedin" ? reach.linkedin({ prospectId: prospect.id, name: prospect.name, taskId, initial }) : setTouch({ channel, taskId, initial });
  const save = useProspectPatch(prospect);
  const canCall = canLogCall(me, prospect);
  const canAct = Boolean(me && !me.view_only && (me.is_admin || isRep(me)));
  const actions = useProspectActions(prospect, { onNewDeal: () => setConverting(true), back: back.to });

  const canEdit = canEditProspect(me, prospect);
  const canEditContact = canEditProspectContact(me, prospect);
  const accountHref = prospect.account ? `/accounts/${prospect.account.id}` : null;
  const tabParam = params.get("tab");
  const tab = tabOf(tabParam);
  const canSales = useCan("review_sales_sourcing");
  const canPartner = useCan("review_partner_sourcing");
  const persona = accountsPersona(me?.role);
  const reviewerRole = usesReviewerViews(persona, canSales, canPartner);
  const isOwner = Boolean(me && (prospect.owner?.id === me.id || prospect.sdr?.id === me.id));
  const openTab = (next: string) =>
    setParams(
      (current) => {
        const copy = new URLSearchParams(current);
        if (next === "overview") copy.delete("tab");
        else copy.set("tab", next);
        return copy;
      },
      { replace: true, state: location.state },
    );

  return (
    <Page>
      <ProspectHeader
        prospect={prospect}
        options={options}
        canEdit={canEdit}
        canAskForContacts={canAskForContacts(me)}
        back={back}
        accountHref={accountHref}
        now={now}
        canCall={canCall}
        onChangeStatus={() => setChangingStatus(true)}
        onAskForContacts={() => setAsking(true)}
        onCall={() => setCall({ prospectId: prospect.id, dialOnOpen: true })}
        onTouch={(channel) => setTouch({ channel })}
        onConvert={canAct ? () => void actions.convert() : undefined}
        onDelete={canDeleteProspect(me, prospect) ? () => setDeleting(true) : undefined}
        reviewer={reviewerRole}
        onSequence={canEdit ? () => setEnrolling(true) : undefined}
        onHistory={() => setHistoryOpen(true)}
      />
      <div className="flex flex-1 flex-col lg:flex-row">
        <div className="min-w-0 flex-1 px-4 md:px-6">
          <Tabs value={tab} onValueChange={openTab}>
            <TabsList data-tour="prospect-tabs" className="-mx-4 px-4 md:-mx-6 md:px-6">
              <TabsTrigger value="overview">Overview</TabsTrigger>
              <TabsTrigger value="activity">Activity</TabsTrigger>
              <TabsTrigger value="outreach">Outreach</TabsTrigger>
              <TabsTrigger value="tasks">Tasks</TabsTrigger>
            </TabsList>
            <TabsContent value="overview">
              <ProspectOverview
                prospect={prospect}
                options={options}
                accountHref={accountHref}
                now={now}
                reviewer={reviewerRole}
                canReview={canReview(me, prospect)}
                canCall={canCall}
                canEdit={canEdit}
                isOwner={isOwner}
                onCall={() => setCall({ prospectId: prospect.id, dialOnOpen: true })}
                onCallStep={(taskId) => setCall({ prospectId: prospect.id, cadenceTaskId: taskId, dialOnOpen: true })}
                onTouchStep={(channel, taskId) => doStep(channel, taskId)}
                onSequence={() => setEnrolling(true)}
                onComment={() => openTab("activity")}
              />
            </TabsContent>
            <TabsContent value="activity" className="py-5">
              <ActivityTab prospectId={prospect.id} canComment={canEdit} now={now} meetingsFirst={tabParam === "meetings"} />
            </TabsContent>
            <TabsContent value="outreach" className="py-5">
              <OutreachTab
                prospect={prospect}
                now={now}
                canCall={canCall}
                toCalls={tabParam === "calls"}
                onLogCall={() => setCall({ prospectId: prospect.id, dialOnOpen: false })}
                onCallStep={(taskId) => setCall({ prospectId: prospect.id, cadenceTaskId: taskId, dialOnOpen: true })}
                onTouchStep={doStep}
              />
            </TabsContent>
            <TabsContent value="tasks" className="py-5">
              <RecordTasks entityType="contact" entityId={prospect.id} name={prospect.name} team={team} meId={me?.id} canEdit={canEdit || canCall} />
            </TabsContent>
          </Tabs>
        </div>
        <aside aria-label="Prospect details" className="w-full shrink-0 border-t border-line lg:w-[22rem] lg:border-t-0 lg:border-l">
          <ProspectDetailsPanel
            prospect={prospect}
            options={options}
            team={team}
            canEdit={canEdit}
            canEditContact={canEditContact}
            canAssign={canAssignProspect(me, prospect)}
            now={now}
            save={save}
          />
        </aside>
      </div>
      {canEdit ? <ProspectStatusDialog prospect={prospect} options={options?.statuses} open={changingStatus} onOpenChange={setChangingStatus} /> : null}
      <CallScreen target={call} onClose={() => setCall(null)} />
      <LogTouchDialog
        key={touch ? `${touch.channel}:${touch.taskId ?? ""}` : "none"}
        channel={touch?.channel ?? null}
        prospect={prospect}
        cadenceTaskId={touch?.taskId}
        initial={touch?.initial}
        onClose={() => setTouch(null)}
      />
      {converting ? <ConvertToDeal prospect={prospect} me={me} team={team} onClose={() => setConverting(false)} onCreated={actions.created} /> : null}
      <Dialog
        open={deleting}
        onOpenChange={setDeleting}
        title={`Delete ${prospect.name || "this prospect"}?`}
        description="Their deals and activity history stay. Their sequence enrollments, tasks, reminders, deal stakeholder links and call recordings are deleted. This can't be undone."
        footer={
          <>
            <Button onClick={() => setDeleting(false)}>Cancel</Button>
            <Button variant="danger" loading={actions.removing} onClick={() => void actions.remove()}>
              Delete prospect
            </Button>
          </>
        }
      >
        {null}
      </Dialog>
      {historyOpen ? <HistorySheet prospectId={prospect.id} options={options} onClose={() => setHistoryOpen(false)} /> : null}
      {enrolling ? <EnrollDialog prospectIds={[prospect.id]} onClose={() => setEnrolling(false)} /> : null}
      {asking && prospect.account ? <AskForContacts account={prospect.account} onClose={() => setAsking(false)} /> : null}
    </Page>
  );
}

export function ProspectRecordPage() {
  const { id = "" } = useParams();
  const location = useLocation();
  const { data: me } = useMe();
  const prospect = useGetProspect(id);
  const { data: options } = useGetProspectOptions({ query: { staleTime: FIVE_MINUTES } });
  const { data: team } = useListTeamMembers({ query: { staleTime: FIVE_MINUTES } });

  const back = backFrom(location.state);

  if (prospect.isLoading) {
    return (
      <Page className="gap-4 p-4 md:p-6">
        <Skeleton className="h-4 w-40" />
        <div className="flex items-center gap-4">
          <Skeleton className="size-11 rounded-full" />
          <Skeleton className="h-7 w-72" />
        </div>
        <div className="grid grid-cols-2 gap-2.5 xl:grid-cols-4">
          {Array.from({ length: 4 }, (_, index) => (
            <Skeleton key={index} className="h-20" />
          ))}
        </div>
        <Skeleton className="h-64" />
      </Page>
    );
  }
  if (prospect.error || !prospect.data) {
    const missing = isApiError(prospect.error) && prospect.error.status === 404;
    return (
      <Page className="justify-center">
        {missing ? (
          <EmptyState
            title="Prospect not found"
            description="They may have been deleted."
            action={
              <Button asChild>
                <Link to={back.to}>Back to {back.label === "Prospects" ? "prospects" : back.label}</Link>
              </Button>
            }
          />
        ) : (
          <ErrorState title="Couldn't load this prospect" action={<Button onClick={() => void prospect.refetch()}>Try again</Button>} />
        )}
      </Page>
    );
  }
  return <ProspectRecord prospect={prospect.data} options={options} team={team} me={me} back={back} />;
}

export default ProspectRecordPage;
