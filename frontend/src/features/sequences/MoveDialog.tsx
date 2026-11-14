import { useEffect, useState } from "react";

import type { PeopleBulkResult } from "@/shared/api/generated/model";
import { checkPeopleMove, movePeople, useListSequences } from "@/shared/api/generated/sequences/sequences";
import { isApiError } from "@/shared/api/http";
import { formatNumber } from "@/shared/lib/format";
import { Button, Dialog, Field, Select, toast } from "@/shared/ui";
import { inTurns } from "./usePeopleSelection";

const people = (count: number) => `${formatNumber(count)} ${count === 1 ? "person" : "people"}`;

/** Who stays where they are, and why. */
export function LeftList({ left }: { left: PeopleBulkResult["left"] }) {
  if (!left?.length) return null;
  return (
    <div className="rounded-lg border border-line bg-surface-subtle px-3 py-2 text-sm">
      <p className="font-medium text-fg">{left.length === 1 ? "1 person stays where they are:" : `${formatNumber(left.length)} people stay where they are:`}</p>
      <ul className="mt-1 flex max-h-48 flex-col gap-1 overflow-y-auto">
        {left.map((person, index) => (
          <li key={`${person.prospect_id}-${index}`} className="text-fg-muted">
            <span className="text-fg">{person.name}</span>: {person.reason}
          </li>
        ))}
      </ul>
    </div>
  );
}

/** Move the ticked people to another sequence: pick it, see who will move and who stays, then confirm. */
export function MoveDialog({ sequenceId, ids, onClose, onDone }: { sequenceId: string; ids: string[]; onClose: () => void; onDone: (result: PeopleBulkResult) => void }) {
  const sequences = useListSequences({ scope: "all" });
  const targets = (sequences.data ?? []).filter((sequence) => sequence.id !== sequenceId && sequence.status === "active" && !sequence.closed_to_new);
  const [to, setTo] = useState("");
  const [check, setCheck] = useState<PeopleBulkResult | null>(null);
  const [busy, setBusy] = useState<"check" | "move" | null>(null);

  useEffect(() => {
    setCheck(null);
    if (!to) return;
    let stale = false;
    setBusy("check");
    inTurns(ids, (part) => checkPeopleMove(sequenceId, { enrollment_ids: part, to_sequence_id: to }))
      .then((result) => !stale && setCheck(result))
      .catch((error: unknown) => !stale && toast.error(isApiError(error) ? error.message : "Couldn't check that sequence"))
      .finally(() => !stale && setBusy(null));
    return () => {
      stale = true;
    };
  }, [to, ids, sequenceId]);

  const move = async () => {
    setBusy("move");
    try {
      onDone(await inTurns(ids, (part) => movePeople(sequenceId, { enrollment_ids: part, to_sequence_id: to })));
      onClose();
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "The move didn't work");
    } finally {
      setBusy(null);
    }
  };

  return (
    <Dialog
      open
      onOpenChange={(open) => !open && onClose()}
      title={`Move ${people(ids.length)} to another sequence`}
      description="They're taken out of this sequence and start the other one at step 1, with the same rep sending. Anyone the other sequence can't take stays here as they are."
      className="w-[min(34rem,calc(100vw-2rem))]"
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button variant="primary" loading={busy === "move"} disabled={!check || check.done === 0 || busy !== null} onClick={() => void move()}>
            {check ? `Move ${people(check.done)}` : "Move"}
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-3">
        <Field label="Move to">
          <Select aria-label="Move to" value={to} onChange={(event) => setTo(event.target.value)}>
            <option value="">{sequences.isLoading ? "Loading sequences…" : targets.length ? "Pick a live sequence" : "No other live sequence takes new people"}</option>
            {targets.map((sequence) => (
              <option key={sequence.id} value={sequence.id}>
                {sequence.name}
              </option>
            ))}
          </Select>
        </Field>
        {busy === "check" ? <p className="text-sm text-fg-muted">Checking who can move…</p> : null}
        {check ? (
          <>
            <p className="text-sm text-fg">{check.done ? `${people(check.done)} will move.` : "Nobody can move to that sequence."}</p>
            <LeftList left={check.left} />
          </>
        ) : null}
      </div>
    </Dialog>
  );
}
