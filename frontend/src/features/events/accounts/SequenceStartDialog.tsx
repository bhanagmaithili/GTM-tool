import { useQueryClient } from "@tanstack/react-query";
import { ChevronDown } from "lucide-react";
import { useState } from "react";

import { getListEventAccountsQueryKey, previewEventSequence, previewMyEventSequence, startEventSequence, startMyEventSequence } from "@/shared/api/generated/event-accounts/event-accounts";
import type { SequencePreview, SequencePreviewPerson } from "@/shared/api/generated/model";
import { useListSequences } from "@/shared/api/generated/sequences/sequences";
import { isApiError } from "@/shared/api/http";
import { cn } from "@/shared/lib/cn";
import { Badge, Button, Dialog, Field, Select, toast } from "@/shared/ui";

import { GROUP_LABEL, type GroupKey } from "./labels";

const FLAG_LABEL: Record<string, string> = { customer: "Customer", ceo: "CEO", below_director: "Below Director", open_deal: "Open deal" };

function PersonRow({ person, showReason }: { person: SequencePreviewPerson; showReason?: boolean }) {
  return (
    <li className="flex flex-wrap items-center gap-2 px-3 py-1.5 text-sm">
      <span className="font-medium break-words text-fg">{person.name}</span>
      {person.title ? <span className="text-xs break-words text-fg-muted">{person.title}</span> : null}
      <span className="text-xs break-words text-fg-muted">{person.account_name ?? "No account"}</span>
      {(person.flags ?? []).map((flag) => (
        <Badge key={flag} tone="warning">
          {FLAG_LABEL[flag] ?? flag}
        </Badge>
      ))}
      {showReason ? <span className="w-full text-xs text-fg-muted">{person.reason}</span> : null}
    </li>
  );
}

/** One group of people under a header with its count. It folds away; the ones to check or leave out start open, a long plain list starts folded. No inner scroll box: the dialog scrolls once. */
function PersonList({ title, people, showReason, tourId, startOpen = true }: { title: string; people: SequencePreviewPerson[]; showReason?: boolean; tourId?: string; startOpen?: boolean }) {
  const [open, setOpen] = useState(startOpen);
  if (!people.length) return null;
  const body = `${tourId ?? title}-list`.replace(/\W+/g, "-");
  return (
    <section className="flex flex-col gap-1" data-tour={tourId}>
      <h3 className="text-sm font-medium text-fg">
        <button type="button" aria-expanded={open} aria-controls={body} onClick={() => setOpen(!open)} className="flex w-full items-center gap-1.5 text-left">
          <ChevronDown aria-hidden className={cn("size-4 shrink-0 text-fg-muted transition-transform", !open && "-rotate-90")} />
          {title} ({people.length})
        </button>
      </h3>
      <ul id={body} hidden={!open} className="divide-y divide-line rounded-md border border-line">
        {people.map((person) => (
          <PersonRow key={person.prospect_id} person={person} showReason={showReason} />
        ))}
      </ul>
    </section>
  );
}

/** Start a reviewed sequence for one group's people (Marketing), or for one of your own accounts (accountId).  Nothing is sent: every step waits for the rep's approval.
 *  After the sequence is picked you see who would start and who is left out and why; nothing starts until you confirm. */
export function SequenceStartDialog({ eventId, group, accountId, open, onClose }: { eventId: string; group: GroupKey; accountId?: string; open: boolean; onClose: () => void }) {
  const queryClient = useQueryClient();
  const { data: sequences } = useListSequences(undefined, { query: { enabled: open } });
  const [sequenceId, setSequenceId] = useState("");
  const [keptName, setKeptName] = useState("");
  const [preview, setPreview] = useState<SequencePreview | null>(null);
  const [checking, setChecking] = useState(false);
  const [busy, setBusy] = useState(false);
  const offered = (sequences ?? []).filter((sequence) => sequence.reviewed && !sequence.closed_to_new);
  const body = (id: string) => (accountId ? { sequence_id: id, group, account_ids: [accountId] } : { sequence_id: id, group });
  const choose = async (id: string) => {
    setSequenceId(id);
    setKeptName(offered.find((sequence) => sequence.id === id)?.name ?? "");
    setPreview(null);
    if (!id) return;
    setChecking(true);
    try {
      const result = accountId ? await previewMyEventSequence(eventId, body(id)) : await previewEventSequence(eventId, body(id));
      setPreview(result);
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "Couldn't check who would start");
    } finally {
      setChecking(false);
    }
  };
  const start = async () => {
    setBusy(true);
    try {
      const result = accountId ? await startMyEventSequence(eventId, body(sequenceId)) : await startEventSequence(eventId, body(sequenceId));
      await queryClient.invalidateQueries({ queryKey: getListEventAccountsQueryKey(eventId) });
      toast.success(`${result.enrolled + result.queued} people started, ${result.left_out.length} left out`);
      onClose();
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "Couldn't start the sequence");
    } finally {
      setBusy(false);
    }
  };
  const chosen = offered.find((sequence) => sequence.id === sequenceId);
  const people = preview?.people ?? [];
  const starting = people.filter((person) => person.status === "will_start");
  const flagged = starting.filter((person) => (person.flags ?? []).length > 0);
  const plain = starting.filter((person) => (person.flags ?? []).length === 0);
  const left = people.filter((person) => person.status === "left_out");
  return (
    <Dialog
      open={open}
      onOpenChange={(next) => !next && onClose()}
      title={`Start a sequence for ${GROUP_LABEL[group]}`}
      description="Only reviewed sequences are listed: each step still waits for the rep's approval. You see who would start first; nothing starts until you confirm."
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button variant="primary" disabled={busy || checking || !preview || preview.counts.will_start === 0} onClick={start} data-tour="event-start-confirm">
            {busy ? "Starting…" : preview ? `Confirm: start ${preview.counts.will_start}` : "Confirm"}
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-3" data-tour="event-start-dialog">
        <Field label="Sequence">
          <Select className="min-w-0" value={sequenceId} onChange={(event) => void choose(event.target.value)}>
            <option value="">Choose a sequence</option>
            {offered.map((sequence) => (
              <option key={sequence.id} value={sequence.id}>
                {sequence.name}
              </option>
            ))}
            {sequenceId && !chosen ? <option value={sequenceId} disabled>{keptName || "Chosen sequence"}</option> : null}
          </Select>
        </Field>
        {sequenceId ? <p className="-mt-2 text-sm break-words text-fg" data-tour="event-start-chosen">{chosen?.name ?? keptName}</p> : null}
        {checking ? <p className="text-sm text-fg-muted">Checking who would start…</p> : null}
        {preview ? (
          <div className="flex flex-col gap-3" data-tour="event-start-preview">
            <p className="text-sm text-fg" data-tour="event-start-counts">
              {preview.counts.people} people at {preview.counts.accounts} accounts: {preview.counts.will_start} will start, {preview.counts.left_out} left out.
            </p>
            <PersonList title="Check these: customers, CEOs, below Director" people={flagged} tourId="event-start-flagged" />
            <PersonList title="Will start" people={plain} startOpen={plain.length <= 10} />
            <PersonList title="Left out" people={left} showReason tourId="event-start-left-out" />
          </div>
        ) : null}
      </div>
    </Dialog>
  );
}
