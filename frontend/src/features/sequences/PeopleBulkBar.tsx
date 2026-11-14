import { ArrowRightLeft, UserMinus } from "lucide-react";
import { useState } from "react";

import type { PeopleBulkResult } from "@/shared/api/generated/model";
import { takePeopleOut } from "@/shared/api/generated/sequences/sequences";
import { isApiError } from "@/shared/api/http";
import { formatNumber } from "@/shared/lib/format";
import type { Selection } from "@/shared/lib/useRowSelection";
import { Button, Dialog, toast } from "@/shared/ui";
import { LeftList, MoveDialog } from "./MoveDialog";
import { inTurns, stillIn, type PickedPerson } from "./usePeopleSelection";

const people = (count: number) => `${formatNumber(count)} ${count === 1 ? "person" : "people"}`;

/** What to do with the people ticked on a sequence's People tab: take them out, or move them to another sequence. */
export function PeopleBulkBar({ sequenceId, selection, onDone }: { sequenceId: string; selection: Selection<PickedPerson>; onDone: () => void }) {
  const [busy, setBusy] = useState<"take" | "move" | "out" | null>(null);
  const [asking, setAsking] = useState<{ what: "take" | "move"; ids: string[] } | null>(null);
  const [left, setLeft] = useState<PeopleBulkResult | null>(null);
  if (selection.count === 0 && !asking && !left) return null;

  const ask = async (what: "take" | "move") => {
    setBusy(what);
    try {
      const ids = stillIn(await selection.resolve());
      if (ids.length) setAsking({ what, ids });
      else toast.error("None of them is still in this sequence.");
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "Couldn't read the people you picked");
    } finally {
      setBusy(null);
    }
  };
  const finish = (result: PeopleBulkResult, words: string) => {
    toast.success(words, { description: result.left?.length ? `${people(result.left.length)} stayed where they are.` : undefined });
    setAsking(null);
    setLeft(result.left?.length ? result : null);
    selection.clear();
    onDone();
  };
  const takeOut = async (ids: string[]) => {
    setBusy("out");
    try {
      const result = await inTurns(ids, (part) => takePeopleOut(sequenceId, { enrollment_ids: part }));
      finish(result, `Took ${people(result.done)} out`);
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "That didn't work");
    } finally {
      setBusy(null);
    }
  };

  return (
    <>
      {selection.count > 0 ? (
        <div
          role="toolbar"
          aria-label="Bulk actions"
          className="fixed bottom-5 left-1/2 z-[250] flex max-w-[calc(100vw-1.5rem)] -translate-x-1/2 items-center gap-1 overflow-x-auto rounded-xl border border-line bg-surface p-1.5 pl-3 font-ui text-sm text-fg shadow-pop"
        >
          <span className="mr-1.5 font-medium whitespace-nowrap tabular-nums">{selection.isAll ? `All ${formatNumber(selection.count)}` : formatNumber(selection.count)} selected</span>
          <Button size="sm" loading={busy === "move"} onClick={() => void ask("move")}>
            <ArrowRightLeft /> Move to another sequence
          </Button>
          <Button size="sm" loading={busy === "take"} onClick={() => void ask("take")}>
            <UserMinus /> Take out
          </Button>
          <Button size="sm" variant="ghost" onClick={selection.clear}>
            Clear
          </Button>
        </div>
      ) : null}
      {asking?.what === "take" ? (
        <Dialog
          open
          onOpenChange={(open) => !open && setAsking(null)}
          title={`Take ${people(asking.ids.length)} out of this sequence?`}
          description="Nothing more is sent to them from it, and their open steps and tasks go. They show as Taken out, and can be added to another sequence."
          footer={
            <>
              <Button variant="ghost" onClick={() => setAsking(null)}>
                Cancel
              </Button>
              <Button variant="danger" loading={busy === "out"} onClick={() => void takeOut(asking.ids)}>
                Take {people(asking.ids.length)} out
              </Button>
            </>
          }
        >
          {null}
        </Dialog>
      ) : null}
      {asking?.what === "move" ? (
        <MoveDialog
          sequenceId={sequenceId}
          ids={asking.ids}
          onClose={() => setAsking(null)}
          onDone={(result) => finish(result, `Moved ${people(result.done)}${result.to_sequence ? ` to ${result.to_sequence}` : ""}${result.queued ? `; ${formatNumber(result.queued)} wait for room` : ""}`)}
        />
      ) : null}
      {left ? (
        <Dialog open onOpenChange={(open) => !open && setLeft(null)} title="Some people stayed where they are" footer={<Button onClick={() => setLeft(null)}>Close</Button>}>
          <LeftList left={left.left} />
        </Dialog>
      ) : null}
    </>
  );
}
