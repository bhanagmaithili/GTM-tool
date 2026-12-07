import { useGetLeadHistory } from "@/shared/api/generated/intake/intake";
import type { InboundLead } from "@/shared/api/generated/model";
import { formatDateTime } from "@/shared/lib/format";
import { Button, Dialog, Skeleton } from "@/shared/ui";
import { ATTRIBUTION_FIELDS } from "./mapping";
import { ATTRIBUTION_LABELS, CLICK_ID_FIELDS, CLICK_ID_LABELS, attributionOf, channelOf } from "./attribution";
import { PushedNotice } from "@/features/marketing/leadscoring/PushedNotice";
import { leadName } from "./leads";

/** What happened to one lead, oldest first: when it arrived, what an agent or a person decided, and who it went to. */
export function LeadHistoryDialog({ lead, onClose }: { lead: InboundLead; onClose: () => void }) {
  const history = useGetLeadHistory(lead.id);
  const attribution = attributionOf(lead);
  const shown = attribution ? [...ATTRIBUTION_FIELDS, ...CLICK_ID_FIELDS].filter((key) => attribution[key]) : [];
  const channel = channelOf(attribution);
  const labelOf = (key: (typeof shown)[number]) => (key in CLICK_ID_LABELS ? CLICK_ID_LABELS[key as keyof typeof CLICK_ID_LABELS] : ATTRIBUTION_LABELS[key as keyof typeof ATTRIBUTION_LABELS]);
  return (
    <Dialog open onOpenChange={(open) => !open && onClose()} title={`${leadName(lead)}: history`} description="Every step this lead has been through, in order." footer={<Button onClick={onClose}>Close</Button>}>
      <PushedNotice leadId={lead.id} />
      {shown.length || channel ? (
        <dl className="mb-4 grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 rounded-md bg-surface-muted px-3 py-2 text-xs" aria-label="Attribution">
          {channel ? (
            <div className="contents">
              <dt className="text-fg-muted">Channel</dt>
              <dd className="min-w-0 break-words font-medium text-fg">{channel}</dd>
            </div>
          ) : null}
          {shown.map((key) => (
            <div key={key} className="contents">
              <dt className="text-fg-muted">{labelOf(key)}</dt>
              <dd className="min-w-0 break-words text-fg">{attribution?.[key]}</dd>
            </div>
          ))}
        </dl>
      ) : null}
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
