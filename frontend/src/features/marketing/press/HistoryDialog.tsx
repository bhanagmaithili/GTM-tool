import { usePressTargetHistory } from "@/shared/api/generated/press-targets/press-targets";
import { formatDate } from "@/shared/lib/format";
import { Button, Dialog, ErrorState, Skeleton } from "@/shared/ui";
import { useTargetMentions } from "./mentionsApi";

/** Every change to a target, newest first, with who made it. */
export function HistoryDialog({ targetId, name, onClose }: { targetId: string; name: string; onClose: () => void }) {
  const history = usePressTargetHistory(targetId);
  const mentions = useTargetMentions(targetId);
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
      {mentions.data?.length ? (
        <div className="mt-3 border-t border-line-subtle pt-3 text-sm">
          <h3 className="mb-1 font-medium">Mentions linked to this target</h3>
          <ul className="flex flex-col gap-1">
            {mentions.data.map((m) => (
              <li key={m.id} className="break-words">
                {m.month} · {m.outlet} ·{" "}
                <a href={m.url} target="_blank" rel="noreferrer" className="text-accent underline">
                  {m.url}
                </a>
              </li>
            ))}
          </ul>
        </div>
      ) : null}
    </Dialog>
  );
}
