import { useState } from "react";
import { Link, useLocation, useParams, useSearchParams } from "react-router-dom";

import { useGetAccount, useGetAccountOptions } from "@/shared/api/generated/accounts/accounts";
import type { AccountDetail, AccountOptions, MeRead, TeamMember } from "@/shared/api/generated/model";
import { useListTeamMembers } from "@/shared/api/generated/team/team";
import { isApiError } from "@/shared/api/http";
import { formatNumber } from "@/shared/lib/format";
import { useMe } from "@/shared/session/me";
import { Button, EmptyState, ErrorState, Page, Skeleton, Tabs, TabsContent, TabsList, TabsTrigger } from "@/shared/ui";
import { AccountDeals } from "./AccountDeals";
import { AccountDetailsPanel } from "./AccountDetailsPanel";
import { AccountHeader } from "./AccountHeader";
import { AccountHistory } from "./AccountHistory";
import { AccountOverview } from "./AccountOverview";
import { AccountProspects } from "./AccountProspects";
import { AccountTimeline } from "./AccountTimeline";
import { EditAccountDialog } from "./EditAccountDialog";
import { StatusDialog } from "./StatusDialog";
import { useAccountPatch } from "./useAccountPatch";

const TABS = ["overview", "activity", "prospects", "deals", "history"] as const;
type Tab = (typeof TABS)[number];
const FIVE_MINUTES = 5 * 60_000;

interface RecordProps {
  account: AccountDetail;
  options: AccountOptions | undefined;
  team: TeamMember[] | undefined;
  me: MeRead | undefined;
  backTo: string;
}

function AccountRecord({ account, options, team, me, backTo }: RecordProps) {
  const location = useLocation();
  const [params, setParams] = useSearchParams();
  const [editingAll, setEditingAll] = useState(false);
  const [changingStatus, setChangingStatus] = useState(false);
  const save = useAccountPatch(account);

  const isAdmin = Boolean(me?.is_admin && !me.impersonated_by);
  // View-as is read-only, and only the account's AE/SDR or an admin may edit it.
  const canEdit = Boolean(me && !me.impersonated_by && (me.is_admin || account.owner?.id === me.id || account.sdr?.id === me.id));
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
      <AccountHeader
        account={account}
        options={options}
        canEdit={canEdit}
        backTo={backTo}
        onChangeStatus={() => setChangingStatus(true)}
        onEditAll={() => setEditingAll(true)}
      />
      <div className="flex flex-1 flex-col lg:flex-row">
        <div className="min-w-0 flex-1 px-4 md:px-6">
          <Tabs value={tab} onValueChange={openTab}>
            <TabsList className="-mx-4 flex-wrap px-4 md:-mx-6 md:px-6">
              <TabsTrigger value="overview">Overview</TabsTrigger>
              <TabsTrigger value="activity">Activity</TabsTrigger>
              <TabsTrigger value="prospects">
                Prospects <span className="text-fg-subtle tabular-nums">{formatNumber(account.prospect_count)}</span>
              </TabsTrigger>
              <TabsTrigger value="deals">
                Deals <span className="text-fg-subtle tabular-nums">{formatNumber(account.deal_count)}</span>
              </TabsTrigger>
              <TabsTrigger value="history">History</TabsTrigger>
            </TabsList>
            <TabsContent value="overview">
              <AccountOverview account={account} options={options} canEdit={canEdit} save={save} openTab={openTab} />
            </TabsContent>
            <TabsContent value="activity" className="py-5">
              <AccountTimeline accountId={account.id} />
            </TabsContent>
            <TabsContent value="prospects" className="py-5">
              <AccountProspects account={{ id: account.id, name: account.name }} />
            </TabsContent>
            <TabsContent value="deals" className="py-5">
              <AccountDeals account={{ id: account.id, name: account.name }} />
            </TabsContent>
            <TabsContent value="history" className="py-3">
              <AccountHistory accountId={account.id} options={options} />
            </TabsContent>
          </Tabs>
        </div>
        <aside aria-label="Account details" className="w-full shrink-0 border-t border-line lg:w-[22rem] lg:border-t-0 lg:border-l">
          <AccountDetailsPanel account={account} options={options} team={team} isAdmin={isAdmin} canEdit={canEdit} save={save} />
        </aside>
      </div>
      {canEdit ? (
        <>
          <EditAccountDialog account={account} options={options} open={editingAll} onOpenChange={setEditingAll} />
          <StatusDialog account={account} options={options} open={changingStatus} onOpenChange={setChangingStatus} />
        </>
      ) : null}
    </Page>
  );
}

export function AccountRecordPage() {
  const { id = "" } = useParams();
  const location = useLocation();
  const { data: me } = useMe();
  const account = useGetAccount(id);
  const { data: options } = useGetAccountOptions({ query: { staleTime: FIVE_MINUTES } });
  const { data: team } = useListTeamMembers({ query: { staleTime: FIVE_MINUTES, enabled: Boolean(me?.is_admin) } });

  const from = (location.state as { from?: unknown } | null)?.from;
  const backTo = typeof from === "string" && (from === "" || from.startsWith("?")) ? `/accounts${from}` : "/accounts";

  if (account.isLoading) {
    return (
      <Page className="gap-4 p-4 md:p-6">
        <Skeleton className="h-4 w-40" />
        <div className="flex items-center gap-4">
          <Skeleton className="size-11" />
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
  if (account.error || !account.data) {
    const missing = isApiError(account.error) && account.error.status === 404;
    return (
      <Page className="justify-center">
        {missing ? (
          <EmptyState
            title="Account not found"
            description="It may have been deleted or merged into another account."
            action={
              <Button asChild>
                <Link to={backTo}>Back to accounts</Link>
              </Button>
            }
          />
        ) : (
          <ErrorState title="Couldn't load this account" action={<Button onClick={() => void account.refetch()}>Try again</Button>} />
        )}
      </Page>
    );
  }
  return <AccountRecord account={account.data} options={options} team={team} me={me} backTo={backTo} />;
}

export default AccountRecordPage;
