import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";

import { approvePause, getListPausesToReviewQueryKey, sendPauseBack, useListPausesToReview } from "@/shared/api/generated/outreach/outreach";
import type { Approved, PauseToReview } from "@/shared/api/generated/model";
import { formatDate, formatRelative } from "@/shared/lib/format";
import { useNow } from "@/shared/lib/useNow";
import { Button, Dialog, EmptyState, ErrorState, Field, Skeleton, Tag, Textarea, toast } from "@/shared/ui";
import { reportError } from "./useRefreshSourcing";

/**
 * Annie's "Pauses to review" (4 Nov 2026): every Pause a rep pressed, already paused so nothing goes meanwhile. Approve keeps it paused;
 * Send back carries the campaign on, its step comes back to the rep, and they get a bell.
 */
export function PausesToReview() {
  const queryClient = useQueryClient();
  const now = useNow();
  const query = useListPausesToReview({ query: { refetchInterval: 60_000 } });
  const [sending, setSending] = useState<PauseToReview | null>(null);
  const [approving, setApproving] = useState<PauseToReview | null>(null);
  const [markFit, setMarkFit] = useState(true);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);

  if (query.isLoading) return <Skeleton className="m-6 h-64" />;
  if (query.error || !query.data) return <ErrorState title="Pauses to review didn't load" />;
  const rows = query.data;

  const run = async (work: () => Promise<unknown>, done: string | ((result: unknown) => string), failed: string) => {
    setBusy(true);
    try {
      const result = await work();
      toast.success(typeof done === "function" ? done(result) : done);
      setSending(null);
      setApproving(null);
      setNote("");
      void queryClient.invalidateQueries({ queryKey: getListPausesToReviewQueryKey() });
    } catch (error) {
      reportError(error, failed);
    } finally {
      setBusy(false);
    }
  };
  if (!rows.length) return <EmptyState className="m-6" title="No pauses waiting for review." />;
  return (
    <>
      <ul aria-label="Pauses to review" className="m-4 divide-y divide-line-subtle rounded-lg border border-line md:m-6">
        {rows.map((row) => (
          <li key={row.batch_id} className="flex flex-wrap items-start justify-between gap-x-4 gap-y-2 px-4 py-3 text-sm">
            <div className="min-w-0 flex-1 basis-72">
              <p className="flex flex-wrap items-center gap-2">
                <span className="font-medium text-fg">{row.rep_name ?? "A rep"}</span>
                <Tag>{row.scope === "account" ? "Whole account" : "This prospect"}</Tag>
                <span className="text-xs text-fg-muted">{formatRelative(row.created_at, now)}</span>
              </p>
              <p className="mt-1 break-words text-fg">
                {row.reason_label}: {row.comment}
              </p>
              <p className="mt-1 text-xs break-words text-fg-muted">
                {row.accounts.length ? `${row.accounts.join(", ")} · ` : ""}
                {row.people.map((person, index) => (
                  <span key={person.pause_id}>
                    {index ? ", " : ""}
                    <Link to={`/prospects/${person.contact_id}`} className="hover:underline">
                      {person.name}
                    </Link>
                    {person.campaign ? ` (${person.campaign})` : ""}
                  </span>
                ))}
                {row.resume_on ? ` · Resumes on ${formatDate(row.resume_on)}` : ""}
              </p>
            </div>
            <span className="flex gap-2">
              <Button size="sm" disabled={busy} onClick={() => setSending(row)}>
                Send back
              </Button>
              <Button size="sm" variant="primary" disabled={busy} onClick={() => (row.scope === "account" ? (setMarkFit(true), setApproving(row)) : void run(() => approvePause(row.batch_id, {}), "Approved: it stays paused", "It wasn't approved"))}>
                Approve
              </Button>
            </span>
          </li>
        ))}
      </ul>
      {approving ? (
        <Dialog
          open
          onOpenChange={(open) => !open && !busy && setApproving(null)}
          title={`Approve ${approving.rep_name ?? "the rep"}'s pause?`}
          description="It stays paused, and leaves the rep's Review & send."
          footer={
            <>
              <Button variant="ghost" disabled={busy} onClick={() => setApproving(null)}>
                Cancel
              </Button>
              <Button
                variant="primary"
                disabled={busy}
                onClick={() =>
                  void run(
                    () => approvePause(approving.batch_id, { mark_not_a_fit: markFit }),
                    (result) => {
                      const marked = (result as Approved | undefined)?.marked ?? 0;
                      const left = (result as Approved | undefined)?.left ?? [];
                      return marked ? `Approved. ${marked} marked Not a fit.${left.length ? ` Left alone: ${left.join("; ")}` : ""}` : left.length ? `Approved. Not marked: ${left.join("; ")}` : "Approved: it stays paused";
                    },
                    "It wasn't approved",
                  )
                }
              >
                Approve
              </Button>
            </>
          }
        >
          <label className="flex items-start gap-2 text-sm text-fg">
            <input type="checkbox" className="mt-0.5 size-4 accent-accent" checked={markFit} onChange={(event) => setMarkFit(event.target.checked)} />
            <span>
              Also mark {approving.accounts.length > 1 ? "these accounts" : approving.accounts[0] ?? "the account"} Not a fit
              <span className="block text-xs text-fg-muted">Its people are rejected, with the rep's reason. An account with a live deal is left alone. An admin can undo it. Untick if the pause is for another reason, such as an acquisition.</span>
            </span>
          </label>
        </Dialog>
      ) : null}
      {sending ? (
        <Dialog
          open
          onOpenChange={(open) => !open && !busy && setSending(null)}
          title={`Send this back to ${sending.rep_name ?? "the rep"}?`}
          description="The campaign carries on from where it stopped, its step comes back to them on Review & send, and they get a bell."
          footer={
            <>
              <Button variant="ghost" disabled={busy} onClick={() => setSending(null)}>
                Cancel
              </Button>
              <Button variant="primary" disabled={busy} onClick={() => void run(() => sendPauseBack(sending.batch_id, { note: note.trim() || null }), "Sent back", "It wasn't sent back")}>
                Send back
              </Button>
            </>
          }
        >
          <Field label="A note for them (optional)">
            <Textarea rows={3} value={note} maxLength={2000} onChange={(event) => setNote(event.target.value)} />
          </Field>
        </Dialog>
      ) : null}
    </>
  );
}
