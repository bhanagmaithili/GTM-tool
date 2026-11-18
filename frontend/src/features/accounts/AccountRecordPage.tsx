import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useLocation, useParams, useSearchParams } from "react-router-dom";

import { RecordTasks } from "@/features/tasks/RecordTasks";

import { useGetAccount, useGetAccountOptions } from "@/shared/api/generated/accounts/accounts";
import type { AccountDetail, AccountOptions, MeRead, TeamMember } from "@/shared/api/generated/model";
import { useListTeamMembers } from "@/shared/api/generated/team/team";
import { isApiError } from "@/shared/api/http";
import { accountTombstone } from "@/shared/api/legacyAccounts";
import { formatDate, formatNumber } from "@/shared/lib/format";
import { useMe } from "@/shared/session/me";
import { Button, EmptyState, ErrorState, Page, Skeleton, Tabs, TabsContent, TabsList, TabsTrigger } from "@/shared/ui";
import { canDeleteAccount, canEditAccount, ownerRights } from "./access";
import { AccountDeals } from "./AccountDeals";
import { AccountDetailsPanel } from "./AccountDetailsPanel";
import { AccountFit } from "./AccountFit";
import { AccountDialogs, type AccountDialog } from "./AccountDialogs";
import { AccountHeader } from "./AccountHeader";
import { AccountHoldBanner } from "./AccountHoldBanner";
import { tabOf } from "./accountTabs";
import { AccountOverview } from "./AccountOverview";
import { AccountProspects } from "./AccountProspects";
import { ActivityTab } from "./ActivityTab";
import { EvidenceSheet } from "./sheets/EvidenceSheet";
import { HistorySheet } from "./sheets/HistorySheet";
import { EditAccountDialog } from "./EditAccountDialog";
import { StatusDialog } from "./StatusDialog";
import { useAccountPatch } from "./useAccountPatch";

const FIVE_MINUTES = 5 * 60_000;

interface RecordProps {
  account: AccountDetail;
  options: AccountOptions | undefined;
  team: TeamMember[] | undefined;
  me: MeRead | undefined;
  backTo: string;
}

/** Why adding everyone here needs a second thought: someone is already in a conversation with them. */
function sequenceWarning(account: AccountDetail): string | null {
  if (account.is_customer) return "This account is a customer.";
  if (account.account_status === "meeting_booked") return "A meeting is booked with this account.";
  if (account.account_status === "in_pipeline" || account.deal_count > 0) return "This account has a deal.";
  return null;
}

function AccountRecord({ account, options, team, me, backTo }: RecordProps) {
  const location = useLocation();
  const [params, setParams] = useSearchParams();
  const [editingAll, setEditingAll] = useState(false);
  const [changingStatus, setChangingStatus] = useState(false);
  const [dialog, setDialog] = useState<AccountDialog | null>(null);
  const [evidence, setEvidence] = useState(false);
  const save = useAccountPatch(account);

  const isAdmin = Boolean(me?.is_admin && !me.view_only);
  // The server's rules (access.ts): its owners or an admin edit it, and the marketing role works Marketing Inbound's accounts.
  const canEdit = canEditAccount(me, account);
  const owners = ownerRights(me, account);
  const tabParam = params.get("tab");
  const tab = tabOf(tabParam);
  const [history, setHistory] = useState(tabParam === "history");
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
        canMerge={isAdmin}
        canDelete={canDeleteAccount(me, account)}
        backTo={backTo}
        onChangeStatus={() => setChangingStatus(true)}
        onEditAll={() => setEditingAll(true)}
        onHistory={() => setHistory(true)}
        onDialog={setDialog}
      />
      <div className="flex flex-1 flex-col lg:flex-row">
        <div className="min-w-0 flex-1 px-4 md:px-6">
          <AccountFit accountId={account.id} />
          <AccountHoldBanner accountId={account.id} accountName={account.name} />
          <Tabs value={tab} onValueChange={openTab}>
            <TabsList className="-mx-4 px-4 md:-mx-6 md:px-6" data-tour="account-tabs">
              <TabsTrigger value="overview">Overview</TabsTrigger>
              <TabsTrigger value="prospects">
                People <span className="text-fg-subtle tabular-nums">{formatNumber(account.prospect_count)}</span>
              </TabsTrigger>
              <TabsTrigger value="activity">Activity</TabsTrigger>
              <TabsTrigger value="deals">
                Deals <span className="text-fg-subtle tabular-nums">{formatNumber(account.deal_count)}</span>
              </TabsTrigger>
              <TabsTrigger value="tasks">Tasks</TabsTrigger>
            </TabsList>
            <TabsContent value="overview">
              <AccountOverview
                account={account}
                canEdit={canEdit}
                canAssign={owners.own}
                isOwner={Boolean(me && (account.owner?.id === me.id || account.sdr?.id === me.id))}
                canWriteBrief={Boolean(me && !me.view_only)}
                save={save}
                openTab={openTab}
                onEvidence={() => setEvidence(true)}
                onSequence={() => setDialog("sequence")}
              />
            </TabsContent>
            <TabsContent value="activity">
              <ActivityTab accountId={account.id} canEdit={canEdit} meetingsOnly={tabParam === "meetings"} />
            </TabsContent>
            <TabsContent value="prospects" className="py-5">
              <AccountProspects account={{ id: account.id, name: account.name }} onSequence={canEdit ? () => setDialog("sequence") : undefined} />
            </TabsContent>
            <TabsContent value="deals" className="py-5">
              <AccountDeals account={{ id: account.id, name: account.name }} />
            </TabsContent>
            <TabsContent value="tasks" className="py-5">
              <RecordTasks entityType="company" entityId={account.id} name={account.name} team={team} meId={me?.id} canEdit={Boolean(me && !me.view_only)} />
            </TabsContent>
          </Tabs>
        </div>
        <aside aria-label="Account details" className="w-full shrink-0 border-t border-line lg:w-[22rem] lg:border-t-0 lg:border-l">
          <AccountDetailsPanel account={account} options={options} team={team} owners={owners} canEdit={canEdit} save={save} />
        </aside>
      </div>
      {canEdit ? (
        <>
          <EditAccountDialog account={account} options={options} open={editingAll} onOpenChange={setEditingAll} />
          <StatusDialog account={account} options={options} open={changingStatus} onOpenChange={setChangingStatus} />
        </>
      ) : null}
      {dialog ? <AccountDialogs account={{ id: account.id, name: account.name }} owners={[account.owner, account.sdr].filter((person): person is NonNullable<typeof person> => Boolean(person)).map((person) => ({ id: person.id, name: person.name }))} dialog={dialog} warn={sequenceWarning(account)} customer={account.is_customer} onClose={() => setDialog(null)} /> : null}
      {evidence ? <EvidenceSheet accountId={account.id} canEdit={canEdit} onClose={() => setEvidence(false)} /> : null}
      {history ? <HistorySheet accountId={account.id} options={options} onClose={() => setHistory(false)} /> : null}
    </Page>
  );
}

/** Where a dead account link went: merged into another account, deleted, or never existed. */
function Gone({ accountId, backTo }: { accountId: string; backTo: string }) {
  const tombstone = useQuery({ queryKey: ["account-tombstone", accountId], queryFn: () => accountTombstone(accountId), retry: false });
  const t = tombstone.data;
  if (tombstone.isLoading) return <Skeleton className="mx-auto h-24 w-80" />;
  const merged = t?.deleted && t.merged_into_id;
  return (
    <EmptyState
      title={merged ? `${t?.name ?? "This account"} was merged into ${t?.merged_into_name}` : t?.deleted ? `${t.name ?? "This account"} was deleted` : "Account not found"}
      description={
        merged
          ? "Its prospects, deals and history are on that account now."
          : t?.deleted
            ? `Deleted ${formatDate(t.deleted_at)}. An admin can restore it from Settings.`
            : "The link may be wrong, or the account never existed."
      }
      action={
        <Button asChild variant={merged ? "primary" : "secondary"}>
          {merged ? <Link to={`/accounts/${t?.merged_into_id}`}>Open {t?.merged_into_name}</Link> : <Link to={backTo}>Back to accounts</Link>}
        </Button>
      }
    />
  );
}

export function AccountRecordPage() {
  const { id = "" } = useParams();
  const location = useLocation();
  const { data: me } = useMe();
  const account = useGetAccount(id);
  const { data: options } = useGetAccountOptions({ query: { staleTime: FIVE_MINUTES } });
  // Everyone needs it: the Tasks tab picks and shows assignees from it, whoever may set the owners.
  const { data: team } = useListTeamMembers({ query: { staleTime: FIVE_MINUTES } });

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
          <Gone accountId={id} backTo={backTo} />
        ) : (
          <ErrorState title="Couldn't load this account" action={<Button onClick={() => void account.refetch()}>Try again</Button>} />
        )}
      </Page>
    );
  }
  return <AccountRecord account={account.data} options={options} team={team} me={me} backTo={backTo} />;
}

export default AccountRecordPage;
