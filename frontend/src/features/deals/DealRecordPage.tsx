import { useMutation } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useLocation, useNavigate, useParams, useSearchParams } from "react-router-dom";

import type { DealDetail, DealOptions, MeRead, TeamMember } from "@/shared/api/generated/model";
import { useGetDeal, useGetDealOptions } from "@/shared/api/generated/deals/deals";
import { useListTeamMembers } from "@/shared/api/generated/team/team";
import { isApiError } from "@/shared/api/http";
import { deleteDeal } from "@/shared/api/legacy";
import { useNow } from "@/shared/lib/useNow";
import { useMe } from "@/shared/session/me";
import { Button, Dialog, EmptyState, ErrorState, Page, Skeleton, Tabs, TabsContent, TabsList, TabsTrigger, toast } from "@/shared/ui";
import { CallHistory } from "@/features/calls/CallHistory";
import { CallScreen, type CallTarget } from "@/features/calls/CallScreen";
import { StageContent } from "@/features/dataroom/StageContent";
import { RecordTasks } from "@/features/tasks/RecordTasks";
import { DealActivity } from "./DealActivity";
import { DealDocuments } from "./DealDocuments";
import { DealEmails } from "./DealEmails";
import { DealDetailsPanel } from "./DealDetailsPanel";
import { DealHeader } from "./DealHeader";
import { DealHistory } from "./DealHistory";
import { DealMeddpicc } from "./DealMeddpicc";
import { DealOverview } from "./DealOverview";
import { StageMoveDialog } from "./StageMoveDialog";
import { useDealPatch } from "./useDealPatch";
import { useRefreshDeals } from "./useRefreshDeals";

const TABS = ["overview", "meddpicc", "activity", "calls", "emails", "tasks", "documents", "history"] as const;
type Tab = (typeof TABS)[number];
const FIVE_MINUTES = 5 * 60_000;

interface Back {
  to: string;
  label: string;
}

/** Back to the pipeline with its filters, or to the record the rep came from. */
function backFrom(state: unknown): Back {
  const { from, backTo, backLabel } = (state ?? {}) as { from?: unknown; backTo?: unknown; backLabel?: unknown };
  if (typeof backTo === "string" && backTo.startsWith("/") && !backTo.startsWith("//")) {
    return { to: backTo, label: typeof backLabel === "string" ? backLabel : "Back" };
  }
  return { to: `/deals${typeof from === "string" && from.startsWith("?") ? from : ""}`, label: "Pipeline" };
}

interface RecordProps {
  deal: DealDetail;
  options: DealOptions | undefined;
  team: TeamMember[] | undefined;
  me: MeRead | undefined;
  back: Back;
}

function DealRecord({ deal, options, team, me, back }: RecordProps) {
  const location = useLocation();
  const navigate = useNavigate();
  const now = useNow();
  const refresh = useRefreshDeals();
  const [params, setParams] = useSearchParams();
  const [moveTo, setMoveTo] = useState<string | null>(null);
  const [deleting, setDeleting] = useState(false);
  const [call, setCall] = useState<CallTarget | null>(null);
  const save = useDealPatch(deal.id);
  // The whole team works the whole pipeline; view-as is read-only.
  const canEdit = Boolean(me && !me.impersonated_by);
  const isAdmin = Boolean(me?.is_admin && !me.impersonated_by);
  const remove = useMutation({
    mutationFn: () => deleteDeal(deal.id),
    onSuccess: () => {
      toast.success(`${deal.name} deleted`, { description: "An admin can restore it from Settings → Trash." });
      refresh();
      navigate(back.to);
    },
    onError: (error) => toast.error(isApiError(error) ? error.message : "Couldn't delete the deal"),
  });

  const logCall: CallTarget = {
    prospectId: null,
    deal: { id: deal.id, name: deal.name, nextStep: deal.next_step, stakeholders: deal.stakeholders.map(({ id, name, title }) => ({ id, name, title })) },
  };
  const tabParam = params.get("tab");
  const tab: Tab = TABS.includes(tabParam as Tab) ? (tabParam as Tab) : "overview";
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
      <DealHeader
        deal={deal}
        options={options}
        canEdit={canEdit}
        isAdmin={isAdmin}
        back={back}
        save={save}
        onMove={setMoveTo}
        onDelete={() => setDeleting(true)}
        onLogCall={() => setCall(logCall)}
      />
      <div className="flex flex-1 flex-col lg:flex-row">
        <div className="min-w-0 flex-1 px-4 md:px-6">
          <Tabs value={tab} onValueChange={openTab}>
            <TabsList className="-mx-4 flex-wrap px-4 md:-mx-6 md:px-6">
              <TabsTrigger value="overview">Overview</TabsTrigger>
              <TabsTrigger value="meddpicc">
                MEDDPICC <span className="text-fg-subtle tabular-nums">{deal.meddpicc.score === null ? "" : `${deal.meddpicc.score}%`}</span>
              </TabsTrigger>
              <TabsTrigger value="activity">Activity</TabsTrigger>
              <TabsTrigger value="calls">Calls</TabsTrigger>
              <TabsTrigger value="emails">Emails</TabsTrigger>
              <TabsTrigger value="tasks">Tasks</TabsTrigger>
              <TabsTrigger value="documents">Documents</TabsTrigger>
              <TabsTrigger value="history">History</TabsTrigger>
            </TabsList>
            <TabsContent value="overview">
              <DealOverview deal={deal} options={options} canEdit={canEdit} now={now} save={save} />
            </TabsContent>
            <TabsContent value="meddpicc">
              <DealMeddpicc deal={deal} options={options} canEdit={canEdit} save={save} />
            </TabsContent>
            <TabsContent value="activity" className="py-5">
              <DealActivity dealId={deal.id} canComment={canEdit} />
            </TabsContent>
            <TabsContent value="calls" className="py-5">
              <CallHistory
                dealId={deal.id}
                action={
                  canEdit ? (
                    <Button size="sm" variant="primary" onClick={() => setCall(logCall)}>
                      Log a call
                    </Button>
                  ) : null
                }
              />
            </TabsContent>
            <TabsContent value="emails" className="py-5">
              <DealEmails deal={deal} options={options} />
            </TabsContent>
            <TabsContent value="tasks" className="py-5">
              <RecordTasks entityType="deal" entityId={deal.id} name={deal.name} team={team} meId={me?.id} canEdit={canEdit} />
            </TabsContent>
            <TabsContent value="documents" className="py-5">
              <StageContent stage={deal.stage} />
              <DealDocuments dealId={deal.id} canEdit={canEdit} />
            </TabsContent>
            <TabsContent value="history" className="py-3">
              <DealHistory dealId={deal.id} options={options} />
            </TabsContent>
          </Tabs>
        </div>
        <aside aria-label="Deal details" className="w-full shrink-0 border-t border-line lg:w-[22rem] lg:border-t-0 lg:border-l">
          <DealDetailsPanel deal={deal} options={options} team={team} canEdit={canEdit} save={save} />
        </aside>
      </div>
      <StageMoveDialog move={moveTo ? { deal, to: moveTo } : null} options={options} onClose={() => setMoveTo(null)} />
      <CallScreen target={call} onClose={() => setCall(null)} />
      <Dialog
        open={deleting}
        onOpenChange={setDeleting}
        title="Delete this deal?"
        description="It leaves the pipeline and every report of open deals. An admin can restore it from Settings → Trash."
        footer={
          <>
            <Button onClick={() => setDeleting(false)}>Cancel</Button>
            <Button variant="danger" loading={remove.isPending} onClick={() => remove.mutate()}>
              Delete deal
            </Button>
          </>
        }
      >
        <p className="text-sm text-fg-muted">{deal.name}</p>
      </Dialog>
    </Page>
  );
}

export function DealRecordPage() {
  const { id = "" } = useParams();
  const location = useLocation();
  const { data: me } = useMe();
  const deal = useGetDeal(id);
  const { data: options } = useGetDealOptions({ query: { staleTime: FIVE_MINUTES } });
  const { data: team } = useListTeamMembers({ query: { staleTime: FIVE_MINUTES } });
  const back = backFrom(location.state);

  if (deal.isLoading) {
    return (
      <Page className="gap-4 p-4 md:p-6">
        <Skeleton className="h-4 w-40" />
        <Skeleton className="h-7 w-80" />
        <div className="grid grid-cols-2 gap-2.5 xl:grid-cols-4">
          {Array.from({ length: 4 }, (_, index) => (
            <Skeleton key={index} className="h-20" />
          ))}
        </div>
        <Skeleton className="h-64" />
      </Page>
    );
  }
  if (deal.error || !deal.data) {
    const missing = isApiError(deal.error) && deal.error.status === 404;
    return (
      <Page className="justify-center">
        {missing ? (
          <EmptyState
            title="Deal not found"
            description="It may have been deleted. An admin can restore it from Settings → Trash."
            action={
              <Button asChild>
                <Link to={back.to}>Back to {back.label === "Pipeline" ? "the pipeline" : back.label}</Link>
              </Button>
            }
          />
        ) : (
          <ErrorState title="Couldn't load this deal" action={<Button onClick={() => void deal.refetch()}>Try again</Button>} />
        )}
      </Page>
    );
  }
  return <DealRecord deal={deal.data} options={options} team={team} me={me} back={back} />;
}

export default DealRecordPage;
