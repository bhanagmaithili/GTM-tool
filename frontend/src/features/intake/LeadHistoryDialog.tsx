import { useGetLeadHistory } from "@/shared/api/generated/intake/intake";
import type { InboundLead } from "@/shared/api/generated/model";
import { formatDateTime } from "@/shared/lib/format";
import { Button, Dialog, Skeleton } from "@/shared/ui";
import { leadName } from "./leads";

/** What happened to one lead, oldest first: when it arrived, what an agent or a person decided, and who it went to. */
export function LeadHistoryDialog({ lead, onClose }: { lead: InboundLead; onClose: () => void }) {
  const history = useGetLeadHistory(lead.id);
  return (
    <Dialog open onOpenChange={(open) => !open && onClose()} title={`${leadName(lead)}: history`} description="Every step this lead has been through, in order." footer={<Button onClick={onClose}>Close</Button>}>
      {history.isLoading ? (
        <Skeleton className="h-24" />
      ) : history.error ? (
        <p className="text-sm text-danger">The history didn't load.</p>
      ) : !history.data?.length ? (
        <p className="text-sm text-fg-muted">Nothing recorded yet. History starts with leads that arrive from now on.</p>
      ) : (
        <ol className="flex flex-col gap-3">
          {history.data.map((event) => (
            <li key={event.id} className="border-l-2 border-line pl-3 text-sm">
              <p className="text-fg">{event.summary}</p>
              <p className="text-xs text-fg-muted">
                {formatDateTime(event.at)}
                {event.by ? ` · ${event.by}` : ""}
                {event.agent ? ` · ${event.agent}` : ""}
              </p>
            </li>
          ))}
        </ol>
      )}
    </Dialog>
  );
}
