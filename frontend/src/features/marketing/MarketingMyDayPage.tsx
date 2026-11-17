import { Inbox, Sun } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";

import { MyDeliverablesDue } from "@/features/events/MyDeliverablesDue";
import { useGetPickup } from "@/shared/api/generated/my-day/my-day";
import { useGetApprovalSettings, useGetTaskQueue, usePutApprovalSettings } from "@/shared/api/generated/tasks/tasks";
import { useListTeamMembers } from "@/shared/api/generated/team/team";
import { formatNumber } from "@/shared/lib/format";
import { dueLabel } from "@/features/tasks/taskDue";
import { isAdminRole, LEADER_ROLES } from "@/shared/session/roles";
import { useMe } from "@/shared/session/me";
import { NeedsAttentionCard } from "./NeedsAttentionCard";
import { ReviewLoadCard } from "./ReviewLoadCard";
import { Button, Card, ErrorState, IconMark, Page, PageHeader, Select, Skeleton, Tag, toast } from "@/shared/ui";

const TZ = Intl.DateTimeFormat().resolvedOptions().timeZone;
const MINUTE = 60_000;

function Count({ label, value, hint, to }: { label: string; value: number | undefined; hint: string; to: string }) {
  return (
    <Link to={to} className="rounded-lg border border-border bg-surface p-4 transition-colors hover:border-brand focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none">
      <div className="text-sm text-fg-muted">{label}</div>
      <div className="mt-1 text-2xl font-semibold tabular-nums">{value === undefined ? "–" : formatNumber(value)}</div>
      <div className="mt-1 text-xs text-fg-muted">{hint}</div>
    </Link>
  );
}

/** Admins only: who the task form offers as the approver until a person picks someone else. */
function DefaultApprover() {
  const settings = useGetApprovalSettings({ query: { staleTime: MINUTE } });
  const team = useListTeamMembers({ query: { staleTime: 5 * MINUTE } }).data;
  const save = usePutApprovalSettings();
  const [busy, setBusy] = useState(false);
  const change = async (id: string) => {
    setBusy(true);
    try {
      await save.mutateAsync({ data: { default_approver_id: id || null } });
      await settings.refetch();
      toast.success("Default approver saved");
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "It wasn't saved");
    } finally {
      setBusy(false);
    }
  };
  return (
    <Card>
      <div className="flex flex-col gap-3 p-4 sm:flex-row sm:items-center">
        <div className="min-w-0 flex-1">
          <div className="text-sm font-medium">Default approver</div>
          <div className="text-xs text-fg-muted">Offered on every new Marketing task as "Approved by". People can pick someone else.</div>
        </div>
        <Select aria-label="Default approver" disabled={busy} value={settings.data?.chosen ? (settings.data.default_approver?.id ?? "") : ""} onChange={(event) => void change(event.target.value)} className="w-full sm:w-56">
          <option value="">{settings.data?.default_approver ? `${settings.data.default_approver.name} (default)` : "Nobody"}</option>
          {team?.map((person) => (
            <option key={person.id} value={person.id}>
              {person.name}
            </option>
          ))}
        </Select>
      </div>
    </Card>
  );
}

/** Marketing's My day: what is waiting on Sales after a hand-off (counts only, nothing to act on here) and this person's own tasks. */
export function MarketingMyDayPage() {
  const pickup = useGetPickup({ tz: TZ }, { query: { staleTime: MINUTE } });
  const tasks = useGetTaskQueue({ scope: "mine", status: "open", tz: TZ }, { query: { staleTime: MINUTE } });
  const mine = tasks.data?.items.length;
  const next = tasks.data?.items.slice(0, 5) ?? [];  // the queue is soonest first, overdue at the top
  const approving = useGetTaskQueue({ scope: "approving", status: "needs_approval", tz: TZ }, { query: { staleTime: MINUTE } }).data?.counts.needs_approval;
  const { data: me } = useMe();
  return (
    <Page>
      <PageHeader
        icon={
          <IconMark>
            <Sun />
          </IconMark>
        }
        title="My day"
        description="Leads waiting for Sales to pick up, your own tasks and your event deliverables."
        actions={
          <Button asChild size="sm" variant="secondary">
            <Link to="/marketing/inbound">
              <Inbox /> Marketing inbound
            </Link>
          </Button>
        }
      />
      <div className="flex flex-col gap-5 px-4 py-5 md:px-6">
        {pickup.error ? (
          <ErrorState title="Couldn't load the pickup numbers" action={<Button onClick={() => void pickup.refetch()}>Try again</Button>} />
        ) : pickup.isLoading ? (
          <Skeleton className="h-24" />
        ) : (
          <Card>
            <div className="grid gap-3 p-4 sm:grid-cols-2 lg:grid-cols-4">
              <Count label="Waiting for Sales" value={pickup.data?.waiting} hint="Handed over, not touched yet" to="/marketing/inbound" />
              <Count label="Past the window" value={pickup.data?.overdue} hint="No touch within 24 hours" to="/marketing/inbound" />
              <Count label="Your open tasks" value={mine} hint="Due or not yet due" to="/marketing/tasks" />
              <Count label="Waiting for your approval" value={approving} hint="Done by their owner" to="/marketing/tasks" />
            </div>
          </Card>
        )}
        {LEADER_ROLES.has(me?.role ?? "") ? <NeedsAttentionCard /> : null}
        <ReviewLoadCard />
        <Card>
          <h2 className="border-b border-line-subtle px-4 py-2.5 text-sm font-medium">Your next tasks</h2>
          {tasks.isLoading ? (
            <Skeleton className="m-4 h-24" />
          ) : next.length ? (
            <ul className="divide-y divide-line-subtle">
              {next.map((task) => (
                <li key={task.id}>
                  <Link to={`/marketing/tasks?task=${task.id}`} className="flex flex-col gap-1 px-4 py-2.5 text-sm hover:bg-surface-raised sm:flex-row sm:items-center sm:gap-3">
                    <span className="min-w-0 font-medium sm:flex-1">{task.title}</span>
                    <span className="flex flex-wrap items-center gap-x-3 gap-y-1">
                      {task.program ? <Tag color="gray">{task.channel ? `${task.program} · ${task.channel}` : task.program}</Tag> : null}
                      <span className="text-xs tabular-nums text-fg-muted">{dueLabel(task.due_at, new Date())}</span>
                    </span>
                  </Link>
                </li>
              ))}
            </ul>
          ) : (
            <p className="px-4 py-3 text-sm text-fg-muted">Nothing due. New tasks show here.</p>
          )}
        </Card>
        {isAdminRole(me?.role) ? <DefaultApprover /> : null}
        <MyDeliverablesDue workspace="marketing" showEmpty />
        <p className="text-sm text-fg-muted">These numbers only look at Sales' work. Marketing doesn't change leads, accounts or deals.</p>
      </div>
    </Page>
  );
}

export default MarketingMyDayPage;
