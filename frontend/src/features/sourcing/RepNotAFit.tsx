import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";

import { dropRepNotAFit, getListRepNotAFitQueryKey, reassignRepNotAFit, useListRepNotAFit } from "@/shared/api/generated/accounts/accounts";
import type { RepNotAFitItem } from "@/shared/api/generated/model";
import { useListTeamMembers } from "@/shared/api/generated/team/team";
import { formatRelative } from "@/shared/lib/format";
import { Button, Dialog, EmptyState, ErrorState, Skeleton, toast } from "@/shared/ui";
import { OwnerFields, type OwnerChoice } from "./OwnerFields";
import { reportError } from "./useRefreshSourcing";

/** Annie's "Marked not a fit by reps": accounts a rep said aren't a fit. Reassign puts one back in play with someone else; Drop keeps it Not a fit with nobody on it. */
export function RepNotAFit() {
  const queryClient = useQueryClient();
  const query = useListRepNotAFit({ query: { refetchInterval: 60_000 } });
  const team = useListTeamMembers().data;
  const [reassigning, setReassigning] = useState<RepNotAFitItem | null>(null);
  const [choice, setChoice] = useState<OwnerChoice>({ ae: "", sdr: "" });
  const [dropping, setDropping] = useState<RepNotAFitItem | null>(null);
  const [busy, setBusy] = useState(false);

  if (query.isLoading) return <Skeleton className="m-6 h-64" />;
  if (query.error || !query.data) return <ErrorState title="Accounts marked not a fit didn't load" />;
  const rows = query.data;

  const run = async (work: () => Promise<void>, failed: string) => {
    setBusy(true);
    try {
      await work();
      setReassigning(null);
      setDropping(null);
      void queryClient.invalidateQueries({ queryKey: getListRepNotAFitQueryKey() });
    } catch (error) {
      reportError(error, failed);
    } finally {
      setBusy(false);
    }
  };
  const openReassign = (row: RepNotAFitItem) => {
    setChoice({ ae: row.suggested_ae?.id ?? "", sdr: row.suggested_sdr?.id ?? "" });
    setReassigning(row);
  };

  if (!rows.length) return <EmptyState title="Nothing marked not a fit by reps" description="When a rep marks a whole account Not a fit, it waits here for you to reassign or drop." />;
  return (
    <>
      <ul className="divide-y divide-line">
        {rows.map((row) => (
          <li key={row.id} className="flex flex-col gap-2 px-4 py-3 md:px-6">
            <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
              <Link to={`/accounts/${row.company_id}`} className="break-words font-medium text-fg hover:underline">
                {row.company}
              </Link>
              {row.domain ? <span className="break-all text-xs text-fg-muted">{row.domain}</span> : null}
            </div>
            <p className="break-words text-sm text-fg">“{row.reason}”</p>
            <p className="text-xs text-fg-muted">
              {row.marked_by ?? "A rep"} marked it {formatRelative(row.marked_at)}. {row.prospects_rejected} prospect{row.prospects_rejected === 1 ? "" : "s"} rejected. Was with {[row.was_ae ? `AE ${row.was_ae}` : null, row.was_sdr ? `SDR ${row.was_sdr}` : null].filter(Boolean).join(", ") || "no rep"}.
            </p>
            <div className="flex flex-wrap gap-1">
              <Button size="sm" variant="primary" disabled={busy} onClick={() => openReassign(row)}>
                Reassign
              </Button>
              <Button size="sm" variant="ghost" disabled={busy} onClick={() => setDropping(row)}>
                Drop
              </Button>
            </div>
          </li>
        ))}
      </ul>
      {reassigning ? (
        <Dialog
          open
          onOpenChange={(open) => !open && !busy && setReassigning(null)}
          title={`Reassign ${reassigning.company}?`}
          description="Not a fit is undone: its prospects come back and their held steps go back to their rep to approve. The new owners take it, with the prospects who followed the last ones, and get a notification."
          footer={
            <>
              <Button variant="ghost" disabled={busy} onClick={() => setReassigning(null)}>
                Cancel
              </Button>
              <Button
                variant="primary"
                loading={busy}
                disabled={!choice.ae && !choice.sdr}
                onClick={() =>
                  void run(async () => {
                    const done = await reassignRepNotAFit(reassigning.id, { ae_id: choice.ae || null, sdr_id: choice.sdr || null });
                    toast.success(`${reassigning.company} is back in play. ${done.prospects_back} prospect${done.prospects_back === 1 ? "" : "s"} back${done.told.length ? `, ${done.told.join(" and ")} told` : ""}.`);
                  }, "That didn't reassign")
                }
              >
                Reassign
              </Button>
            </>
          }
        >
          <OwnerFields team={team} value={choice} onChange={setChoice} suggestedAe={reassigning.suggested_ae} suggestedSdr={reassigning.suggested_sdr} />
        </Dialog>
      ) : null}
      {dropping ? (
        <Dialog
          open
          onOpenChange={(open) => !open && !busy && setDropping(null)}
          title={`Drop ${dropping.company}?`}
          description="It stays Not a fit and comes off its owners' lists, with the prospects who followed them. The account stays in the CRM."
          footer={
            <>
              <Button variant="ghost" disabled={busy} onClick={() => setDropping(null)}>
                Cancel
              </Button>
              <Button variant="primary" loading={busy} onClick={() => void run(async () => void (await dropRepNotAFit(dropping.id)), "That didn't drop")}>
                Drop
              </Button>
            </>
          }
        >
          {null}
        </Dialog>
      ) : null}
    </>
  );
}
