import { useState } from "react";

import { useChangeContentRun } from "@/shared/api/generated/content/content";
import type { ContentRunItem } from "@/shared/api/generated/model";
import { formatDate } from "@/shared/lib/format";
import { Button, Field, Input, Tag, Textarea, toast } from "@/shared/ui";
import { STATUS } from "../review/pieces";

/** One period: the theme, notes and references the theme step collects, the draft piece it started and how many of its tasks are still open. */
export function RunCard({ run, onSaved }: { run: ContentRunItem; onSaved: () => void }) {
  const change = useChangeContentRun();
  const [theme, setTheme] = useState(run.theme ?? "");
  const [notes, setNotes] = useState(run.notes ?? "");
  const [refs, setRefs] = useState(run.references ?? "");
  const dirty = theme !== (run.theme ?? "") || notes !== (run.notes ?? "") || refs !== (run.references ?? "");
  const piece = run.piece_status ? (STATUS[run.piece_status] ?? { label: run.piece_status, color: "gray" as const }) : null;
  const save = async () => {
    try {
      await change.mutateAsync({ runId: run.id, data: { theme, notes, references: refs } });
      toast.success("Saved");
      onSaved();
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "That wasn't saved");
    }
  };
  return (
    <li className="flex flex-col gap-2 rounded-lg border border-line p-3">
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <span className="font-medium">Period of {formatDate(run.period_start)}</span>
        {piece ? <Tag color={piece.color}>Piece: {piece.label}</Tag> : null}
        <span className="text-fg-muted">{run.open_steps} open task{run.open_steps === 1 ? "" : "s"}</span>
      </div>
      <Field label="Theme">
        <Input value={theme} onChange={(event) => setTheme(event.target.value)} />
      </Field>
      <Field label="Notes">
        <Textarea rows={2} value={notes} onChange={(event) => setNotes(event.target.value)} />
      </Field>
      <Field label="References">
        <Textarea rows={2} value={refs} onChange={(event) => setRefs(event.target.value)} />
      </Field>
      <div>
        <Button size="sm" disabled={!dirty} loading={change.isPending} onClick={() => void save()}>
          Save
        </Button>
      </div>
    </li>
  );
}
