import { Link } from "react-router-dom";

import { useGetPickup } from "@/shared/api/generated/my-day/my-day";
import { formatNumber } from "@/shared/lib/format";
import { Button, Card, ErrorState, Skeleton } from "@/shared/ui";
import { viewerZone } from "../review/utcTime";

const TZ = viewerZone();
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

/** The four count tiles. "Your open tasks" is the same number as the list below (counts.open of GET /marketing/my-day); "Waiting for your approval" is counts.to_approve, the To approve tab of Review & send. */
export function MyDayTiles({ open, approve }: { open: number | undefined; approve?: number | undefined }) {
  const pickup = useGetPickup({ tz: TZ }, { query: { staleTime: MINUTE } });
  if (pickup.error) return <ErrorState title="Couldn't load the pickup numbers" action={<Button onClick={() => void pickup.refetch()}>Try again</Button>} />;
  if (pickup.isLoading) return <Skeleton className="h-24" />;
  return (
    <Card>
      <div className="grid gap-3 p-4 sm:grid-cols-2 lg:grid-cols-4">
        <Count label="Waiting for Sales" value={pickup.data?.waiting} hint="Handed over, not touched yet" to="/marketing/inbound" />
        <Count label="Past the window" value={pickup.data?.overdue} hint="No touch within 24 hours" to="/marketing/inbound" />
        <Count label="Your open tasks" value={open} hint="Due or not yet due" to="/marketing/my-day?tab=my_day" />
        <Count label="Waiting for your approval" value={approve} hint="Pieces to approve" to="/marketing/review-send?scope=approving" />
      </div>
    </Card>
  );
}
