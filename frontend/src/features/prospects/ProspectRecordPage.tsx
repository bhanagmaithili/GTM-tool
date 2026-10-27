import { useState } from "react";
import { Link, useLocation, useParams, useSearchParams } from "react-router-dom";

import type { MeRead, ProspectDetail, ProspectOptions, TeamMember } from "@/shared/api/generated/model";
import { useGetProspect, useGetProspectOptions } from "@/shared/api/generated/prospects/prospects";
import { useListTeamMembers } from "@/shared/api/generated/team/team";
import { isApiError } from "@/shared/api/http";
import { useNow } from "@/shared/lib/useNow";
import { useFlag, useMe } from "@/shared/session/me";
import { Button, EmptyState, ErrorState, Page, Skeleton, Tabs, TabsContent, TabsList, TabsTrigger } from "@/shared/ui";
import { canAssignProspect, canEditProspect, canFindPeople } from "./access";
import { FindPeopleSheet } from "./FindPeopleSheet";
import { ProspectActivity } from "./ProspectActivity";
import { ProspectDetailsPanel } from "./ProspectDetailsPanel";
import { ProspectHeader } from "./ProspectHeader";
import { ProspectHistory } from "./ProspectHistory";
import { ProspectOverview } from "./ProspectOverview";
import { ProspectStatusDialog } from "./ProspectStatusDialog";
import { useProspectPatch } from "./useProspectPatch";

const TABS = ["overview", "activity", "history"] as const;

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
type Tab = (typeof TABS)[number];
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
  const accountsV2 = useFlag("accounts_v2");
  const [params, setParams] = useSearchParams();
  const [changingStatus, setChangingStatus] = useState(false);
  const [finding, setFinding] = useState(false);
  const save = useProspectPatch(prospect);

  const canEdit = canEditProspect(me, prospect);
  const accountHref = prospect.account ? (accountsV2 ? `/accounts/${prospect.account.id}` : `/account-sourcing/${prospect.account.id}`) : null;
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
      <ProspectHeader
        prospect={prospect}
        options={options}
        canEdit={canEdit}
        canFindPeople={canFindPeople(me)}
        back={back}
        accountHref={accountHref}
        now={now}
        onChangeStatus={() => setChangingStatus(true)}
        onFindPeople={() => setFinding(true)}
      />
      <div className="flex flex-1 flex-col lg:flex-row">
        <div className="min-w-0 flex-1 px-4 md:px-6">
          <Tabs value={tab} onValueChange={openTab}>
            <TabsList className="-mx-4 flex-wrap px-4 md:-mx-6 md:px-6">
              <TabsTrigger value="overview">Overview</TabsTrigger>
              <TabsTrigger value="activity">Activity</TabsTrigger>
              <TabsTrigger value="history">History</TabsTrigger>
            </TabsList>
            <TabsContent value="overview">
              <ProspectOverview prospect={prospect} options={options} accountHref={accountHref} now={now} />
            </TabsContent>
            <TabsContent value="activity" className="py-5">
              <ProspectActivity prospectId={prospect.id} canComment={canEdit} />
            </TabsContent>
            <TabsContent value="history" className="py-3">
              <ProspectHistory prospectId={prospect.id} options={options} />
            </TabsContent>
          </Tabs>
        </div>
        <aside aria-label="Prospect details" className="w-full shrink-0 border-t border-line lg:w-[22rem] lg:border-t-0 lg:border-l">
          <ProspectDetailsPanel
            prospect={prospect}
            options={options}
            team={team}
            canEdit={canEdit}
            canAssign={canAssignProspect(me, prospect)}
            now={now}
            save={save}
          />
        </aside>
      </div>
      {canEdit ? <ProspectStatusDialog prospect={prospect} options={options?.statuses} open={changingStatus} onOpenChange={setChangingStatus} /> : null}
      {finding && prospect.account ? (
        <FindPeopleSheet open onOpenChange={setFinding} account={{ id: prospect.account.id, name: prospect.account.name }} />
      ) : null}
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
