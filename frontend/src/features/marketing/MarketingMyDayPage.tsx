import { Inbox, Sun } from "lucide-react";
import { Link } from "react-router-dom";

import { MyDeliverablesDue } from "@/features/events/MyDeliverablesDue";
import { useGetPickup } from "@/shared/api/generated/my-day/my-day";
import { useGetTaskQueue } from "@/shared/api/generated/tasks/tasks";
import { formatNumber } from "@/shared/lib/format";
import { Button, Card, ErrorState, IconMark, Page, PageHeader, Skeleton } from "@/shared/ui";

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

/** Marketing's My day: what is waiting on Sales after a hand-off (counts only, nothing to act on here) and this person's own tasks. */
export function MarketingMyDayPage() {
  const pickup = useGetPickup({ tz: TZ }, { query: { staleTime: MINUTE } });
  const tasks = useGetTaskQueue({ scope: "mine", status: "open", tz: TZ }, { query: { staleTime: MINUTE } });
  const mine = tasks.data?.items.length;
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
            <div className="grid gap-3 p-4 sm:grid-cols-3">
              <Count label="Waiting for Sales" value={pickup.data?.waiting} hint="Handed over, not touched yet" to="/marketing/inbound" />
              <Count label="Past the window" value={pickup.data?.overdue} hint="No touch within 24 hours" to="/marketing/inbound" />
              <Count label="Your open tasks" value={mine} hint="Due or not yet due" to="/marketing/tasks" />
            </div>
          </Card>
        )}
        <MyDeliverablesDue workspace="marketing" showEmpty />
        <p className="text-sm text-fg-muted">These numbers only look at Sales' work. Marketing doesn't change leads, accounts or deals.</p>
      </div>
    </Page>
  );
}

export default MarketingMyDayPage;
