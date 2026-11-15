import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { getListEventAccountsQueryKey, startEventSequence, startMyEventSequence } from "@/shared/api/generated/event-accounts/event-accounts";
import { useListSequences } from "@/shared/api/generated/sequences/sequences";
import { isApiError } from "@/shared/api/http";
import { Button, Dialog, Field, Select, toast } from "@/shared/ui";

import { GROUP_LABEL, type GroupKey } from "./labels";

/** Start a reviewed sequence for one group's people (Marketing), or for one of your own accounts (accountId).  Nothing is sent: every step waits for the rep's approval. */
export function SequenceStartDialog({ eventId, group, accountId, open, onClose }: { eventId: string; group: GroupKey; accountId?: string; open: boolean; onClose: () => void }) {
  const queryClient = useQueryClient();
  const { data: sequences } = useListSequences(undefined, { query: { enabled: open } });
  const [sequenceId, setSequenceId] = useState("");
  const [busy, setBusy] = useState(false);
  const offered = (sequences ?? []).filter((sequence) => sequence.reviewed && !sequence.closed_to_new);
  const start = async () => {
    setBusy(true);
    try {
      const result = accountId ? await startMyEventSequence(eventId, { sequence_id: sequenceId, group, account_ids: [accountId] }) : await startEventSequence(eventId, { sequence_id: sequenceId, group });
      await queryClient.invalidateQueries({ queryKey: getListEventAccountsQueryKey(eventId) });
      toast.success(`${result.enrolled + result.queued} people started, ${result.left_out.length} left out`);
      onClose();
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "Couldn't start the sequence");
    } finally {
      setBusy(false);
    }
  };
  return (
    <Dialog
      open={open}
      onOpenChange={(next) => !next && onClose()}
      title={`Start a sequence for ${GROUP_LABEL[group]}`}
      description="Only reviewed sequences are listed: each step still waits for the rep's approval. People a rule stops, such as do not contact, are left out."
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button variant="primary" disabled={busy || !sequenceId} onClick={start}>
            {busy ? "Starting…" : "Start"}
          </Button>
        </>
      }
    >
      <Field label="Sequence">
        <Select value={sequenceId} onChange={(event) => setSequenceId(event.target.value)}>
          <option value="">Choose a sequence</option>
          {offered.map((sequence) => (
            <option key={sequence.id} value={sequence.id}>
              {sequence.name}
            </option>
          ))}
        </Select>
      </Field>
    </Dialog>
  );
}
