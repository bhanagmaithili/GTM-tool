import { Link } from "react-router-dom";

import { useGetPickup } from "@/shared/api/generated/my-day/my-day";
import { useGetTaskQueue } from "@/shared/api/generated/tasks/tasks";
import { formatNumber } from "@/shared/lib/format";
import { Button, Card, ErrorState, Skeleton } from "@/shared/ui";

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

/** The four count tiles. "Your open tasks" is the same number as the list below (counts.open of GET /marketing/my-day). */
export function MyDayTiles({ open }: { open: number | undefined }) {
  const pickup = useGetPickup({ tz: TZ }, { query: { staleTime: MINUTE } });
  const approving = useGetTaskQueue({ scope: "approving", status: "needs_approval", tz: TZ }, { query: { staleTime: MINUTE } }).data?.counts.needs_approval;
  if (pickup.error) return <ErrorState title="Couldn't load the pickup numbers" action={<Button onClick={() => void pickup.refetch()}>Try again</Button>} />;
  if (pickup.isLoading) return <Skeleton className="h-24" />;
  return (
    <Card>
      <div className="grid gap-3 p-4 sm:grid-cols-2 lg:grid-cols-4">
        <Count label="Waiting for Sales" value={pickup.data?.waiting} hint="Handed over, not touched yet" to="/marketing/inbound" />
        <Count label="Past the window" value={pickup.data?.overdue} hint="No touch within 24 hours" to="/marketing/inbound" />
        <Count label="Your open tasks" value={open} hint="Due or not yet due" to="/marketing/my-day?tab=my_day" />
        <Count label="Waiting for your approval" value={approving} hint="Done by their owner" to="/marketing/my-day?tab=my_day" />
      </div>
    </Card>
  );
}
