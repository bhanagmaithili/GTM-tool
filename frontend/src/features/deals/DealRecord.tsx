import { useMutation } from "@tanstack/react-query";
import { useState, type ReactNode } from "react";
import { useLocation, useNavigate, useSearchParams } from "react-router-dom";

import type {
  DealDetail,
  DealOptions,
  MeRead,
  TeamMember,
} from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { deleteDeal } from "@/shared/api/legacy";
import { useNow } from "@/shared/lib/useNow";
import {
  Button,
  Dialog,
  Page,
  Tabs,
  TabsContent,
  TabsList,
  TabsTrigger,
  toast,
} from "@/shared/ui";
import { CallHistory } from "@/features/calls/CallHistory";
import { CallScreen, type CallTarget } from "@/features/calls/CallScreen";
import { StageContent } from "@/features/dataroom/StageContent";
import { DealMeetings } from "@/features/meetings/RecordMeetings";
import { RecordTasks } from "@/features/tasks/RecordTasks";
import { DealActivity } from "./DealActivity";
import { DealDocuments } from "./DealDocuments";
import { DealEmails } from "./DealEmails";
import { DealDetailsPanel } from "./DealDetailsPanel";
import { DealHeader } from "./DealHeader";
import { DealCyclePanel } from "@/features/dealcycle/DealCyclePanel";
import { DealHistory } from "./DealHistory";
import { DealMeddpicc } from "./DealMeddpicc";
import { DealStageNotes } from "./DealStageNotes";
import { DealOverview } from "./DealOverview";
import { asDealTab, type DealTab } from "./dealTabs";
import { StageMoveDialog } from "./StageMoveDialog";
import { useDealPatch } from "./useDealPatch";
import { useRefreshDeals } from "./useRefreshDeals";

export interface Back {
  to: string;
  label: string;
}

/** The pipeline's side panel: one column with Details as a tab, the panel's own toolbar, and a tab that stays put as the rep steps through deals. */
export interface PanelMode {
  toolbar: ReactNode;
  tab: DealTab;
  onTab: (tab: DealTab) => void;
  onDeleted: () => void;
}

interface Props {
  deal: DealDetail;
  options: DealOptions | undefined;
  team: TeamMember[] | undefined;
  me: MeRead | undefined;
  back: Back;
  panel?: PanelMode;
}

/** One deal: its header, the tabs, the details and the dialogs they open; a full page, or the pipeline's side panel. */
export function DealRecord({ deal, options, team, me, back, panel }: Props) {
  const location = useLocation();
  const navigate = useNavigate();
  const now = useNow();
  const refresh = useRefreshDeals();
  const [params, setParams] = useSearchParams();
  const [moveTo, setMoveTo] = useState<string | null>(null);
  const [deleting, setDeleting] = useState(false);
  const [call, setCall] = useState<CallTarget | null>(null);
  const [emailId, setEmailId] = useState<string | null>(null);
  const save = useDealPatch(deal.id);
  // The whole team works the whole pipeline; view-as is read-only.
  const canEdit = Boolean(me && !me.impersonated_by);
  const isAdmin = Boolean(me?.is_admin && !me.impersonated_by);
  const remove = useMutation({
    mutationFn: () => deleteDeal(deal.id),
    onSuccess: () => {
      toast.success(`${deal.name} deleted`, {
        description: "An admin can restore it from Settings → Trash.",
      });
      refresh();
      setDeleting(false);
      if (panel) panel.onDeleted();
      else navigate(back.to);
    },
    onError: (error) =>
      toast.error(
        isApiError(error) ? error.message : "Couldn't delete the deal",
      ),
  });

  const logCall: CallTarget = {
    prospectId: null,
    deal: {
      id: deal.id,
      name: deal.name,
      nextStep: deal.next_step,
      stakeholders: deal.stakeholders.map(({ id, name, title }) => ({
        id,
        name,
        title,
      })),
    },
  };
  const tab = panel ? panel.tab : asDealTab(params.get("tab"), false);
  const openTab = (value: string) => {
    const next = asDealTab(value, Boolean(panel));
    if (panel) {
      panel.onTab(next);
      return;
    }
    setParams(
      (current) => {
        const copy = new URLSearchParams(current);
        if (next === "overview") copy.delete("tab");
        else copy.set("tab", next);
        return copy;
      },
      { replace: true, state: location.state },
    );
  };
  const details = (
    <DealDetailsPanel
      deal={deal}
      options={options}
      team={team}
      canEdit={canEdit}
      save={save}
    />
  );

  const tabs = (
    <Tabs value={tab} onValueChange={openTab}>
      <TabsList
        className={panel ? "-mx-4 px-4" : "-mx-4 px-4 md:-mx-6 md:px-6"}
      >
        <TabsTrigger value="overview">Overview</TabsTrigger>
        {panel ? <TabsTrigger value="details">Details</TabsTrigger> : null}
        <TabsTrigger value="cycle" data-tour="deal-tab-cycle">
          Deal cycle
        </TabsTrigger>
        <TabsTrigger value="meddpicc">
          MEDDPICC{" "}
          <span className="text-fg-subtle tabular-nums">
            {deal.meddpicc.score === null ? "" : `${deal.meddpicc.score}%`}
          </span>
        </TabsTrigger>
        <TabsTrigger value="activity">Activity</TabsTrigger>
        <TabsTrigger value="meetings">Meetings</TabsTrigger>
        <TabsTrigger value="calls">Calls</TabsTrigger>
        <TabsTrigger value="emails">Emails</TabsTrigger>
        <TabsTrigger value="tasks">Tasks</TabsTrigger>
        <TabsTrigger value="documents" data-tour="deal-tab-documents">
          Documents
        </TabsTrigger>
        <TabsTrigger value="history">History</TabsTrigger>
      </TabsList>
      <TabsContent value="overview">
        <DealOverview
          deal={deal}
          options={options}
          canEdit={canEdit}
          now={now}
          save={save}
        />
      </TabsContent>
      {panel ? (
        <TabsContent value="details" className="-mx-4">
          {details}
        </TabsContent>
      ) : null}
      <TabsContent value="cycle" className="py-5">
        <DealCyclePanel dealId={deal.id} stages={options?.stages} />
      </TabsContent>
      <TabsContent value="meddpicc">
        <DealMeddpicc
          deal={deal}
          options={options}
          canEdit={canEdit}
          save={save}
        />
      </TabsContent>
      <TabsContent value="activity" className="py-5">
        <DealActivity dealId={deal.id} canComment={canEdit} />
      </TabsContent>
      <TabsContent value="meetings" className="py-5">
        <DealMeetings dealId={deal.id} />
      </TabsContent>
      <TabsContent value="calls" className="py-5">
        <CallHistory
          dealId={deal.id}
          action={
            canEdit ? (
              <Button
                size="sm"
                variant="primary"
                onClick={() => setCall(logCall)}
              >
                Log a call
              </Button>
            ) : null
          }
        />
      </TabsContent>
      <TabsContent value="emails" className="py-5">
        <DealEmails deal={deal} options={options} focus={emailId} />
      </TabsContent>
      <TabsContent value="tasks" className="py-5">
        <RecordTasks
          entityType="deal"
          entityId={deal.id}
          name={deal.name}
          team={team}
          meId={me?.id}
          canEdit={canEdit}
        />
      </TabsContent>
      <TabsContent value="documents" className="py-5">
        <StageContent stage={deal.stage} />
        <DealDocuments
          dealId={deal.id}
          canEdit={canEdit}
          onOpenEmail={(id) => {
            setEmailId(id);
            openTab("emails");
          }}
        />
      </TabsContent>
      <TabsContent value="history" className="flex flex-col gap-3 py-3">
        <DealStageNotes deal={deal} options={options} canEdit={canEdit} />
        <DealHistory dealId={deal.id} options={options} />
      </TabsContent>
    </Tabs>
  );

  const header = (
    <DealHeader
      deal={deal}
      options={options}
      canEdit={canEdit}
      isAdmin={isAdmin}
      back={back}
      toolbar={panel?.toolbar}
      save={save}
      onMove={setMoveTo}
      onDelete={() => setDeleting(true)}
      onLogCall={() => setCall(logCall)}
    />
  );
  const dialogs = (
    <>
      <StageMoveDialog
        move={moveTo ? { deal, to: moveTo } : null}
        options={options}
        onClose={() => setMoveTo(null)}
      />
      <CallScreen target={call} onClose={() => setCall(null)} />
      <Dialog
        open={deleting}
        onOpenChange={setDeleting}
        title="Delete this deal?"
        description="It leaves the pipeline and every report of open deals. An admin can restore it from Settings → Trash."
        footer={
          <>
            <Button onClick={() => setDeleting(false)}>Cancel</Button>
            <Button
              variant="danger"
              loading={remove.isPending}
              onClick={() => remove.mutate()}
            >
              Delete deal
            </Button>
          </>
        }
      >
        <p className="text-sm text-fg-muted">{deal.name}</p>
      </Dialog>
    </>
  );

  if (panel) {
    return (
      <div className="flex flex-col">
        {header}
        <div className="px-4">{tabs}</div>
        {dialogs}
      </div>
    );
  }
  return (
    <Page>
      {header}
      <div className="flex flex-1 flex-col lg:flex-row">
        <div className="min-w-0 flex-1 px-4 md:px-6">{tabs}</div>
        <aside
          aria-label="Deal details"
          className="w-full shrink-0 border-t border-line lg:w-[22rem] lg:border-t-0 lg:border-l"
        >
          {details}
        </aside>
      </div>
      {dialogs}
    </Page>
  );
}
