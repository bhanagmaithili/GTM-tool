import { useControlAuditTrail, useControlReviewLog } from "@/shared/api/generated/marketing-control-panel/marketing-control-panel";
import { formatDateTime } from "@/shared/lib/format";
import { Button, Dialog, Skeleton } from "@/shared/ui";
import { useState } from "react";

/** What changed on the motion and why, newest first. Entries by the System are data loads. */
export function ReviewLog({ motionKey }: { motionKey: string }) {
  const query = useControlReviewLog(motionKey);
  if (query.isPending) return <Skeleton className="h-16 w-full" />;
  const rows = query.data ?? [];
  if (rows.length === 0) return <p className="text-sm text-fg-muted">Nothing has been changed on this motion yet. Verdicts and plan changes are logged here.</p>;
  return (
    <ul className="flex flex-col divide-y divide-line-subtle">
      {rows.map((r) => <li key={r.id} className="py-2 text-sm"><span className="text-fg-muted">{formatDateTime(r.at)}, {r.by?.name ?? "System"}. </span>{r.text}</li>)}
    </ul>
  );
}

const ACTIONS: Record<string, string> = { create: "Created", edit: "Edited", reassign: "Reassigned", redate: "Re-dated", park: "Parked", restart: "Restarted", delete: "Deleted" };

/** The full audit trail of one channel, action item or motion: who changed which field, from what to what. */
export function HistoryButton({ recordId, label }: { recordId: string; label: string }) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <Button variant="ghost" size="sm" aria-label={`History of ${label}`} onClick={() => setOpen(true)}>History</Button>
      {open ? <Dialog open onOpenChange={setOpen} title={`History of ${label}`} description="Every change to this record, newest first."><Trail recordId={recordId} /></Dialog> : null}
    </>
  );
}

function Trail({ recordId }: { recordId: string }) {
  const query = useControlAuditTrail({ record_id: recordId });
  if (query.isPending) return <Skeleton className="h-16 w-full" />;
  const rows = query.data ?? [];
  if (rows.length === 0) return <p className="text-sm text-fg-muted">No changes recorded.</p>;
  return (
    <ul className="flex flex-col divide-y divide-line-subtle">
      {rows.map((r) => (
        <li key={r.id} className="py-2 text-sm">
          <span className="text-fg-muted">{formatDateTime(r.at)}, {r.by?.name ?? "System"}. </span>{ACTIONS[r.action] ?? r.action}{r.field ? ` ${r.field.replace(/_/g, " ")}` : ""}
          {r.old_value || r.new_value ? <span className="block text-xs text-fg-muted">{r.old_value ?? "empty"} → {r.new_value ?? "empty"}</span> : null}
        </li>
      ))}
    </ul>
  );
}
