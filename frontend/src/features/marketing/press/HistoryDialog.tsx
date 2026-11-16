import { usePressTargetHistory } from "@/shared/api/generated/press-targets/press-targets";
import { formatDate } from "@/shared/lib/format";
import { Button, Dialog, ErrorState, Skeleton } from "@/shared/ui";

/** Every change to a target, newest first, with who made it. */
export function HistoryDialog({ targetId, name, onClose }: { targetId: string; name: string; onClose: () => void }) {
  const history = usePressTargetHistory(targetId);
  return (
    <Dialog open onOpenChange={(open) => !open && onClose()} title={`History: ${name}`} footer={<Button onClick={onClose}>Close</Button>}>
      {history.isLoading ? (
        <Skeleton className="h-24" />
      ) : history.error || !history.data ? (
        <ErrorState title="Couldn't load the history" />
      ) : (
        <ul className="flex flex-col divide-y divide-line-subtle text-sm">
          {history.data.map((event) => (
            <li key={event.id} className="py-2">
              <span className="block break-words">{event.body ?? event.kind}</span>
              <span className="text-fg-muted">
                {event.by?.name ?? "Someone"} · {formatDate(event.created_at)}
              </span>
            </li>
          ))}
        </ul>
      )}
    </Dialog>
  );
}
