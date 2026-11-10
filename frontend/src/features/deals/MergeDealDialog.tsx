import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { isApiError } from "@/shared/api/http";
import { mergeDeals, openDealsAt, previewMerge } from "@/shared/api/legacy";
import { Button, Dialog, toast } from "@/shared/ui";

const NAMES: Record<string, string> = {
  activities: "activities and emails",
  meetings: "meetings",
  deal_documents: "documents",
  deal_stage_history: "stage moves",
  deal_cycle_drafts: "drafts",
  deal_cycle_reminders: "reminders",
  deal_commitment: "commitments",
  deal_cycle_meetings: "meeting briefs",
  deal_cycle_documents: "generated documents",
  deal_stage_note: "stage notes",
  deal_stage_requests: "stage requests",
  intent_signal: "intent signals",
  intent_alerts: "intent alerts",
  intent_watch: "intent watch",
  company_stage_milestones: "milestones",
  salesnav_watch_queue: "Sales Navigator queue",
  campaign_pause: "campaign pauses",
  custom_demos: "custom demos",
  call_recordings: "call recordings",
  event_participations: "event links",
  people: "people",
  tasks: "tasks",
};

interface Props {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  dealId: string;
  dealName: string;
  companyId: string | null;
  onMerged: () => void;
}

/** Merge another deal at this account into this one: this deal stays, and what moves is shown first. The Head of Sales and admins only. */
export function MergeDealDialog({ open, onOpenChange, dealId, dealName, companyId, onMerged }: Props) {
  const client = useQueryClient();
  const [otherId, setOtherId] = useState("");
  const others = useQuery({ queryKey: ["open-deals-at", companyId], queryFn: () => openDealsAt(companyId ?? ""), enabled: open && Boolean(companyId) });
  const candidates = (others.data ?? []).filter((deal) => deal.id !== dealId);
  const preview = useQuery({ queryKey: ["merge-preview", dealId, otherId], queryFn: () => previewMerge(dealId, otherId), enabled: open && Boolean(otherId) });
  const merge = useMutation({
    mutationFn: () => mergeDeals(dealId, otherId),
    onSuccess: (done) => {
      void client.invalidateQueries();
      toast.success(`“${done.other_name}” merged into “${done.survivor_name}”`, { description: "You can undo it for 7 days from this deal's page." });
      onOpenChange(false);
      onMerged();
    },
    onError: (error) => toast.error(isApiError(error) ? error.message : "Couldn't merge those deals"),
  });
  const moves = Object.entries(preview.data?.moves ?? {});

  return (
    <Dialog
      open={open}
      onOpenChange={(next) => !merge.isPending && onOpenChange(next)}
      title="Merge another deal into this one"
      footer={
        <>
          <Button onClick={() => onOpenChange(false)} disabled={merge.isPending}>
            Cancel
          </Button>
          <Button variant="primary" disabled={!otherId || !preview.data} loading={merge.isPending} onClick={() => merge.mutate()}>
            Merge into {dealName}
          </Button>
        </>
      }
    >
      <p className="mb-3 text-sm text-fg-muted">
        “{dealName}” stays. The deal you pick moves its records onto it, and is kept for 7 days so the merge can be undone. Nothing is deleted.
      </p>
      {others.isSuccess && candidates.length === 0 ? <p className="text-sm">This account has no other open deal.</p> : null}
      <fieldset className="flex flex-col gap-1.5">
        {candidates.map((deal) => (
          <label key={deal.id} className="flex items-start gap-2 text-sm">
            <input type="radio" name="merge-other" className="mt-1" checked={otherId === deal.id} onChange={() => setOtherId(deal.id)} />
            <span>
              {deal.name}
              {deal.separate_label ? ` (separate deal: ${deal.separate_label})` : ""}
            </span>
          </label>
        ))}
      </fieldset>
      {preview.data ? (
        <div className="mt-3 rounded-lg border border-border bg-surface-muted p-3 text-sm">
          <div className="font-medium">What moves onto “{dealName}”</div>
          {moves.length ? (
            <ul className="mt-1 list-disc pl-5">
              {moves.map(([name, count]) => (
                <li key={name}>
                  {count} {NAMES[name] ?? name}
                </li>
              ))}
            </ul>
          ) : (
            <div className="text-fg-muted">Nothing to move.</div>
          )}
          {preview.data.fills.length ? <div className="mt-1 text-fg-muted">Empty fields here take the other deal's: {preview.data.fills.join(", ")}.</div> : null}
        </div>
      ) : null}
    </Dialog>
  );
}
