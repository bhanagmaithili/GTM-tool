import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import {
  getListEventAccountsQueryKey,
  getPreviewNewEventCompaniesQueryKey,
  useCreateNewEventCompanies,
  usePreviewNewEventCompanies,
} from "@/shared/api/generated/event-accounts/event-accounts";
import { isApiError } from "@/shared/api/http";
import { useCan } from "@/shared/session/me";
import { Button, Skeleton, toast } from "@/shared/ui";

/**
 * Companies on the list that no CRM account matches. Pressing Send to review puts exactly the ones listed in the sourcing review queue, tagged with this event, after a count
 * check. No account, owner or rotation turn is made until the reviewer approves. A company with no domain, or whose domain an account or the queue already has, is left out and says why.
 * Nothing is sent.
 */
export function NewCompaniesPanel({ eventId }: { eventId: string }) {
  const queryClient = useQueryClient();
  const mayApprove = useCan("make_event_accounts");
  const preview = usePreviewNewEventCompanies(eventId, { query: { enabled: mayApprove } });
  const create = useCreateNewEventCompanies();
  const [busy, setBusy] = useState(false);
  if (!mayApprove) return <p className="text-sm text-fg-muted">Someone who sends an event's companies to review does this.</p>;
  if (preview.isLoading) return <Skeleton className="h-24" />;
  const data = preview.data;
  if (!data) return <p role="alert" className="text-sm text-danger">The list didn't load.</p>;
  if (!data.items.length) return <p className="text-sm text-fg-muted">Every approved company on the list already has an account.</p>;
  const make = async () => {
    setBusy(true);
    try {
      const done = await create.mutateAsync({ eventId, params: { expected: data.will_create } });
      await Promise.all([queryClient.invalidateQueries({ queryKey: getPreviewNewEventCompaniesQueryKey(eventId) }), queryClient.invalidateQueries({ queryKey: getListEventAccountsQueryKey(eventId) })]);
      toast.success(`Sent ${done.created} ${done.created === 1 ? "company" : "companies"} to review`);
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "That didn't save");
      await queryClient.invalidateQueries({ queryKey: getPreviewNewEventCompaniesQueryKey(eventId) });
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="flex min-w-0 flex-col gap-3" data-testid="new-companies">
      <p className="text-sm">{data.will_create} {data.will_create === 1 ? "company" : "companies"} would go to {data.queue}, tagged with this event{data.skipped ? `; ${data.skipped} left out` : ""}. They get an account and an owner only when the reviewer approves them.</p>
      <ul className="flex min-w-0 flex-col divide-y divide-line-subtle rounded-md border border-line-subtle">
        {data.items.map((item) => (
          <li key={item.row_id} className="min-w-0 px-3 py-2">
            <p className="break-words text-sm font-medium">{item.name}{item.domain ? <span className="font-normal text-fg-muted"> · {item.domain}</span> : null}</p>
            <p className="break-words text-xs text-fg-muted">{item.note ?? "Goes to review"}</p>
          </li>
        ))}
      </ul>
      {data.will_create ? <div><Button size="sm" disabled={busy} onClick={() => void make()}>Send {data.will_create} to review</Button></div> : null}
    </div>
  );
}
