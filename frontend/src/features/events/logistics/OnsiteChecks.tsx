import { eventLogisticsChangeOnsiteCheck, eventLogisticsGenerateOnsite } from "@/shared/api/generated/event-logistics/event-logistics";
import { Button, Card, CardBody, CardHeader, EmptyState, Skeleton, Tag } from "@/shared/ui";
import { useLogistics } from "./shared";

/** The QR code, scanner licences and phone capture, each tried before the doors open. */
export function OnsiteChecks({ eventId }: { eventId: string }) {
  const { data, query, busy, change } = useLogistics(eventId);
  if (query.isLoading) return <Skeleton className="h-24" />;
  if (!data) return null;
  return (
    <Card data-tour="event-onsite">
      <CardHeader title="On-site tools" actions={<span className="text-xs text-fg-muted">{data.summary.onsite_done} of {data.summary.onsite_total} tested</span>} />
      <CardBody>
        {data.onsite.length === 0 ? (
          <EmptyState title="No on-site tests yet" action={data.can_edit ? <Button size="sm" disabled={busy} onClick={() => void change(() => eventLogisticsGenerateOnsite(eventId))}>Add the standard tests</Button> : undefined} />
        ) : (
          <ul className="divide-y divide-line-subtle text-sm">
            {data.onsite.map((c) => (
              <li key={c.id} className="flex flex-wrap items-center gap-2 py-1.5">
                <label className="flex min-w-52 flex-1 items-center gap-2">
                  <input type="checkbox" checked={c.status === "done"} disabled={!data.can_edit || busy} onChange={(e) => void change(() => eventLogisticsChangeOnsiteCheck(eventId, c.id, { status: e.target.checked ? "done" : "pending" }))} />
                  {c.name}
                </label>
                {c.status === "done" ? <Tag color="green">Tested{c.tested_by ? ` by ${c.tested_by.name}` : ""}</Tag> : <Tag color="amber">Not tested</Tag>}
              </li>
            ))}
          </ul>
        )}
      </CardBody>
    </Card>
  );
}
