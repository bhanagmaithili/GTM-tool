import { useState } from "react";

import { useChangeContentRun, useDraftContentRunNow } from "@/shared/api/generated/content/content";
import type { ContentRunItem } from "@/shared/api/generated/model";
import { formatDate } from "@/shared/lib/format";
import { Button, Field, Input, Tag, Textarea, toast } from "@/shared/ui";
import { STATUS } from "../review/pieces";
import { PackageAgainButton } from "./PackageAgainButton";
import { RedraftButton } from "./RedraftButton";
import { AGENT_STATE } from "./sequences";

/** One period: the theme, notes and references the theme step collects, the draft piece it started and how many of its tasks are still open. */
export function RunCard({ run, onSaved, hasAgent = false, canStart = false }: { run: ContentRunItem; onSaved: () => void; hasAgent?: boolean; canStart?: boolean }) {
  const change = useChangeContentRun();
  const draft = useDraftContentRunNow();
  const agent = run.agent_state ? (AGENT_STATE[run.agent_state] ?? { label: run.agent_state, color: "gray" as const }) : null;
  const canDraft = hasAgent && canStart && (!run.agent_state || run.agent_state === "waiting" || run.agent_state === "failed" || run.agent_state === "needs_attention");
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
  const startAgent = async () => {
    try {
      await draft.mutateAsync({ runId: run.id });
      toast.success("The agent is drafting. The piece will appear in Review & send");
      onSaved();
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "That didn't start");
      onSaved();
    }
  };
  return (
    <li className="flex flex-col gap-2 rounded-lg border border-line p-3">
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <span className="font-medium">Period of {formatDate(run.period_start)}</span>
        {piece ? <Tag color={piece.color}>Piece: {piece.label}</Tag> : null}
        <span className="text-fg-muted">{run.open_steps} open task{run.open_steps === 1 ? "" : "s"}</span>
      </div>
      {hasAgent ? (
        <div className="flex flex-wrap items-center gap-2 text-sm">
          {agent ? <Tag color={agent.color}>{agent.label}</Tag> : <Tag color="gray">Written by a person</Tag>}
          {run.agent_message ? <span className="text-fg-muted">{run.agent_message}</span> : null}
          {canDraft ? (
            <Button size="sm" loading={draft.isPending} onClick={() => void startAgent()}>
              Draft it now
            </Button>
          ) : null}
          {hasAgent && canStart && run.agent_state === "drafted" && run.piece_id ? <RedraftButton run={run} onSaved={onSaved} /> : null}
          {hasAgent && canStart && run.agent_state === "package_failed" && run.piece_id ? <PackageAgainButton run={run} onSaved={onSaved} /> : null}
        </div>
      ) : null}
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
