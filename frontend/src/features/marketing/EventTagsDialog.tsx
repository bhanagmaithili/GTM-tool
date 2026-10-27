import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { isApiError } from "@/shared/api/http";
import { eventTagOptions, moveEventTags, undoEventTagMoves, type EventTagMove } from "@/shared/api/legacyMarketing";
import { formatNumber } from "@/shared/lib/format";
import { Button, Dialog, Skeleton, toast } from "@/shared/ui";
import { useRefreshMarketing } from "./useRefreshMarketing";

const plural = (count: number, word: string) => `${formatNumber(count)} ${word}${count === 1 ? "" : "s"}`;

/** Admins: turn records already tagged to an event into Marketing Inbound leads, with a preview first and a way back. */
export function EventTagsDialog({ onClose }: { onClose: () => void }) {
  const refresh = useRefreshMarketing();
  const options = useQuery({ queryKey: ["marketing-event-tags"], queryFn: eventTagOptions });
  const [picked, setPicked] = useState<string[]>([]);
  const [preview, setPreview] = useState<EventTagMove | null>(null);
  const [undoing, setUndoing] = useState(false);
  const [busy, setBusy] = useState(false);
  const o = options.data;
  const moved = o ? o.moved_accounts + o.moved_prospects : 0;

  const run = async (work: () => Promise<void>) => {
    setBusy(true);
    try {
      await work();
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "That didn't go through");
    } finally {
      setBusy(false);
    }
  };
  const toggle = (event: string) => {
    setPreview(null);
    setPicked(picked.includes(event) ? picked.filter((e) => e !== event) : [...picked, event]);
  };
  const move = () =>
    run(async () => {
      const result = await moveEventTags(picked, false);
      toast.success(`${plural(result.accounts, "account")} and ${plural(result.prospects, "prospect")} moved to Marketing Inbound`);
      setPicked([]);
      setPreview(null);
      refresh();
      void options.refetch();
    });
  const undo = () =>
    run(async () => {
      const result = await undoEventTagMoves();
      toast.success(`${plural(result.accounts, "account")} and ${plural(result.prospects, "prospect")} moved back`);
      setUndoing(false);
      refresh();
      void options.refetch();
    });

  return (
    <Dialog
      open
      onOpenChange={(open) => !open && !busy && onClose()}
      title="Import from event tags"
      description="Pick the events that count as marketing. Their tagged accounts (with all their prospects) and tagged prospects become Marketing Inbound leads and leave the sales lists. Owners, status, notes and history stay as they are."
      footer={
        <>
          {moved ? (
            undoing ? (
              <Button variant="danger" className="mr-auto" loading={busy} onClick={() => void undo()}>
                Move all {formatNumber(moved)} back
              </Button>
            ) : (
              <Button variant="ghost" className="mr-auto" disabled={busy} onClick={() => setUndoing(true)}>
                Undo earlier imports
              </Button>
            )
          ) : null}
          <Button disabled={busy || !picked.length} onClick={() => void run(async () => setPreview(await moveEventTags(picked, true)))}>
            Preview
          </Button>
          <Button variant="primary" loading={busy && !undoing} disabled={!preview || (!preview.accounts && !preview.prospects)} onClick={() => void move()}>
            Move to Marketing Inbound
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-3 text-sm">
        {options.isLoading ? (
          <Skeleton className="h-32" />
        ) : !o?.events.length ? (
          <p className="text-fg-muted">No event tags to import. Tag accounts or prospects to an event first.</p>
        ) : (
          <ul className="max-h-72 divide-y divide-line-subtle overflow-y-auto rounded-lg border border-line">
            {o.events.map((option) => (
              <li key={option.event}>
                <label className="flex cursor-pointer items-center gap-3 px-3 py-2 hover:bg-surface-raised">
                  <input type="checkbox" className="accent-accent" checked={picked.includes(option.event)} onChange={() => toggle(option.event)} />
                  <span className="min-w-0 flex-1 truncate text-fg">{option.event}</span>
                  <span className="shrink-0 text-xs text-fg-muted tabular-nums">
                    {plural(option.accounts, "account")} · {plural(option.prospects, "tagged prospect")}
                  </span>
                </label>
              </li>
            ))}
          </ul>
        )}
        {preview ? (
          <p className="rounded-lg bg-surface-raised px-3 py-2 text-fg">
            This moves <strong>{plural(preview.accounts, "account")}</strong> and <strong>{plural(preview.prospects, "prospect")}</strong>, every prospect of those accounts
            included.
            {preview.accounts_with_deals
              ? ` ${plural(preview.accounts_with_deals, "account")} already ${preview.accounts_with_deals === 1 ? "has a deal; it stays" : "have deals; they stay"} in the pipeline.`
              : ""}
          </p>
        ) : null}
        {undoing ? <p className="text-danger">This puts every record earlier event-tag imports moved back in the sales lists. Click again to confirm.</p> : null}
      </div>
    </Dialog>
  );
}
