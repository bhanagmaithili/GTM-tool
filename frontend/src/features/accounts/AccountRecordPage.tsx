import { ArrowLeft, ExternalLink, Flag, Pencil } from "lucide-react";
import { useState } from "react";
import { Link, useLocation, useParams, useSearchParams } from "react-router-dom";

import { useGetAccount, useGetAccountOptions } from "@/shared/api/generated/accounts/accounts";
import type { AccountDetail, AccountOptions } from "@/shared/api/generated/model";
import { useListTeamMembers } from "@/shared/api/generated/team/team";
import { isApiError } from "@/shared/api/http";
import { formatDate, formatNumber, formatRelative, humanize } from "@/shared/lib/format";
import { useMe } from "@/shared/session/me";
import {
  Badge,
  Button,
  Card,
  EmptyState,
  ErrorState,
  Page,
  PageHeader,
  Skeleton,
  Tabs,
  TabsContent,
  TabsList,
  TabsTrigger,
} from "@/shared/ui";
import { AccountDetailsPanel } from "./AccountDetailsPanel";
import { AccountHistory } from "./AccountHistory";
import { AccountProspects } from "./AccountProspects";
import { AccountTimeline } from "./AccountTimeline";
import { EditAccountDialog } from "./EditAccountDialog";
import { labelFor, statusTone, tierTone } from "./labels";
import { StatusDialog } from "./StatusDialog";

type NarrativeField = "description" | "account_thesis" | "why_now" | "beacon_angle" | "outbound_summary" | "rep_feedback";

const NARRATIVE: { field: NarrativeField; label: string }[] = [
  { field: "account_thesis", label: "Account thesis" },
  { field: "why_now", label: "Why now" },
  { field: "beacon_angle", label: "Beacon angle" },
  { field: "outbound_summary", label: "Outbound summary" },
  { field: "rep_feedback", label: "Rep feedback" },
  { field: "description", label: "About the company" },
];

const TABS = ["overview", "activity", "prospects", "history"] as const;
type Tab = (typeof TABS)[number];

function Overview({ account, options, canEdit, onEdit }: { account: AccountDetail; options?: AccountOptions; canEdit: boolean; onEdit: () => void }) {
  const notes = NARRATIVE.filter(({ field }) => account[field]?.trim());
  const reason = account.account_status_reason?.trim();
  return (
    <div className="flex flex-col gap-5 py-4">
      {reason ? (
        <p className="rounded-lg border border-line bg-surface-raised px-3 py-2 text-sm">
          <span className="font-medium">{labelFor(options?.statuses, account.account_status)}:</span> {reason}
        </p>
      ) : null}
      {notes.length ? (
        notes.map(({ field, label }) => (
          <section key={field}>
            <h3 className="text-xs font-semibold tracking-wide text-fg-muted uppercase">{label}</h3>
            <p className="mt-1 text-sm whitespace-pre-line text-fg">{account[field]}</p>
          </section>
        ))
      ) : (
        <EmptyState
          title="No research notes yet"
          description="Add the account thesis, why now and Beacon angle so anyone picking this account up knows the story."
          action={canEdit ? <Button onClick={onEdit}>Add notes</Button> : undefined}
        />
      )}
      {account.use_case.length || account.events.length ? (
        <div className="flex flex-col gap-2 border-t border-line-subtle pt-4 text-sm">
          {account.use_case.length ? (
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="mr-1 text-fg-muted">Use cases</span>
              {account.use_case.map((value) => <Badge key={value} tone="accent">{humanize(value)}</Badge>)}
            </div>
          ) : null}
          {account.events.length ? (
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="mr-1 text-fg-muted">Events</span>
              {account.events.map((value) => <Badge key={value}>{value}</Badge>)}
            </div>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}

function Stat({ label, value, hint }: { label: string; value: string; hint?: string }) {
  return (
    <div title={hint} className="rounded-xl border border-line bg-surface px-3 py-2.5">
      <div className="text-xs text-fg-muted">{label}</div>
      <div className="mt-0.5 truncate text-base font-semibold text-fg tabular-nums">{value}</div>
    </div>
  );
}

function RecordSkeleton() {
  return (
    <Page className="p-4 md:p-6">
      <Skeleton className="h-8 w-64" />
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
        {Array.from({ length: 4 }, (_, index) => <Skeleton key={index} className="h-16" />)}
      </div>
      <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_22rem]">
        <Skeleton className="h-80" />
        <Skeleton className="h-80" />
      </div>
    </Page>
  );
}

export function AccountRecordPage() {
  const { id = "" } = useParams();
  const location = useLocation();
  const [params, setParams] = useSearchParams();
  const [editing, setEditing] = useState(false);
  const [changingStatus, setChangingStatus] = useState(false);
  const { data: me } = useMe();
  const account = useGetAccount(id);
  const { data: options } = useGetAccountOptions({ query: { staleTime: 5 * 60_000 } });
  const { data: team } = useListTeamMembers({ query: { staleTime: 5 * 60_000, enabled: Boolean(me?.is_admin) } });

  const from = (location.state as { from?: unknown } | null)?.from;
  const backTo = typeof from === "string" && from.startsWith("?") ? `/accounts${from}` : "/accounts";
  const tabParam = params.get("tab");
  const tab: Tab = TABS.includes(tabParam as Tab) ? (tabParam as Tab) : "overview";

  if (account.isLoading) return <RecordSkeleton />;
  if (account.error || !account.data) {
    const missing = isApiError(account.error) && account.error.status === 404;
    return (
      <Page className="p-4 md:p-6">
        {missing ? (
          <EmptyState
            title="Account not found"
            description="It may have been deleted or merged into another account."
            action={<Button asChild><Link to={backTo}>Back to accounts</Link></Button>}
          />
        ) : (
          <ErrorState title="Couldn't load this account" action={<Button onClick={() => void account.refetch()}>Try again</Button>} />
        )}
      </Page>
    );
  }

  const record = account.data;
  const isAdmin = Boolean(me?.is_admin);
  const isOwner = Boolean(me && (record.owner?.id === me.id || record.sdr?.id === me.id));
  // View-as is read-only, and only the account's AE/SDR or an admin may edit it.
  const canEdit = Boolean(me && !me.impersonated_by && (isAdmin || isOwner));
  const status = labelFor(options?.statuses, record.account_status);
  const disposition = labelFor(options?.dispositions, record.disposition);

  return (
    <Page className="p-4 md:p-6">
      <PageHeader
        eyebrow={
          <Link to={backTo} className="inline-flex items-center gap-1 hover:text-fg">
            <ArrowLeft className="h-3.5 w-3.5" /> Accounts
          </Link>
        }
        title={record.name}
        description={
          <span className="inline-flex flex-wrap items-center gap-x-2 gap-y-1">
            {record.domain_unresolved ? (
              <Badge tone="warning">No real domain yet</Badge>
            ) : (
              <a href={`https://${record.domain}`} target="_blank" rel="noreferrer" className="text-accent hover:underline">
                {record.domain}
              </a>
            )}
            <span>· Added {formatDate(record.created_at)}{record.created_by_name ? ` by ${record.created_by_name}` : ""}</span>
          </span>
        }
        actions={
          <>
            <Button asChild variant="ghost" size="sm">
              <Link to={`/account-sourcing/${record.id}`}>
                <ExternalLink className="h-3.5 w-3.5" /> Classic view
              </Link>
            </Button>
            {canEdit ? (
              <>
                <Button size="sm" onClick={() => setChangingStatus(true)}>
                  <Flag className="h-3.5 w-3.5" /> Change status
                </Button>
                <Button size="sm" variant="primary" onClick={() => setEditing(true)}>
                  <Pencil className="h-3.5 w-3.5" /> Edit details
                </Button>
              </>
            ) : null}
          </>
        }
      />

      <div className="flex flex-wrap items-center gap-1.5">
        {record.icp_tier ? (
          <Badge tone={tierTone(record.icp_tier)}>
            {humanize(record.icp_tier)}{record.icp_score !== null ? ` · ICP ${record.icp_score}` : ""}
          </Badge>
        ) : null}
        <Badge tone={statusTone(record.account_status)}>{status ?? "No status"}</Badge>
        {disposition ? <Badge tone="info">{disposition}</Badge> : null}
        {record.priority_tag ? <Badge tone="accent">{record.priority_tag}</Badge> : null}
        {record.lead_origin === "marketing" ? (
          <Badge tone="success">Marketing{record.marketing_channel ? ` · ${humanize(record.marketing_channel)}` : ""}</Badge>
        ) : null}
        {record.recommended_outreach_lane ? (
          <Badge>Lane: {labelFor(options?.lanes, record.recommended_outreach_lane)}</Badge>
        ) : null}
      </div>

      <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
        <Stat label="Prospects" value={formatNumber(record.prospect_count)} hint="People at this account" />
        <Stat label="Deals" value={formatNumber(record.deal_count)} hint="Open and closed deals" />
        <Stat label="Last enriched" value={record.enriched_at ? formatRelative(record.enriched_at) : "Never"} />
        <Stat label="Last updated" value={formatRelative(record.updated_at)} />
      </div>

      <div className="grid items-start gap-4 lg:grid-cols-[minmax(0,1fr)_22rem]">
        <Card className="min-w-0">
          <Tabs
            value={tab}
            onValueChange={(next) =>
              setParams((current) => {
                const copy = new URLSearchParams(current);
                if (next === "overview") copy.delete("tab");
                else copy.set("tab", next);
                return copy;
              }, { replace: true, state: location.state })
            }
          >
            <TabsList className="flex-wrap px-3">
              <TabsTrigger value="overview">Overview</TabsTrigger>
              <TabsTrigger value="activity">Activity</TabsTrigger>
              <TabsTrigger value="prospects">Prospects · {formatNumber(record.prospect_count)}</TabsTrigger>
              <TabsTrigger value="history">History</TabsTrigger>
            </TabsList>
            <TabsContent value="overview" className="px-4">
              <Overview account={record} options={options} canEdit={canEdit} onEdit={() => setEditing(true)} />
            </TabsContent>
            <TabsContent value="activity" className="px-4">
              <AccountTimeline accountId={record.id} />
            </TabsContent>
            <TabsContent value="prospects">
              <AccountProspects accountId={record.id} />
            </TabsContent>
            <TabsContent value="history" className="px-4">
              <AccountHistory accountId={record.id} options={options} />
            </TabsContent>
          </Tabs>
        </Card>
        <AccountDetailsPanel account={record} team={team} isAdmin={isAdmin && !me?.impersonated_by} canEdit={canEdit} />
      </div>

      {canEdit ? (
        <>
          <EditAccountDialog account={record} options={options} open={editing} onOpenChange={setEditing} />
          <StatusDialog account={record} options={options} open={changingStatus} onOpenChange={setChangingStatus} />
        </>
      ) : null}
    </Page>
  );
}

export default AccountRecordPage;
