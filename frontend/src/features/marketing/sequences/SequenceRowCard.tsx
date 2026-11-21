import { Pencil } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";

import type { SequencePageRow } from "@/shared/api/generated/model";
import { formatDate } from "@/shared/lib/format";
import { Button } from "@/shared/ui";
import { ProgressStrip } from "./ProgressStrip";
import { RunStepsEditor } from "./RunStepsEditor";
import { APPROVAL_SETTINGS_PATH, CONTROL_PANEL_PATH, takeActionPath } from "./takeAction";

const HEAD_COLOUR: Record<string, string> = { late: "text-danger", due_soon: "text-warning", waiting: "text-warning", awaiting_approval: "text-warning", on_track: "text-success", paused: "text-fg-muted", draft: "text-fg-muted" };

function Fact({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex min-w-0 flex-col gap-0.5">
      <span className="text-xs text-fg-muted">{label}</span>
      <div className="text-sm">{children}</div>
    </div>
  );
}

/** One sequence: where it stands this period, in a plain sentence, with the person's next step one click away. It shows; My day and Review & send are where the work is done. */
export function SequenceRowCard({ row, onEdit, onPause }: { row: SequencePageRow; onEdit: () => void; onPause: () => void }) {
  const [steps, setSteps] = useState(false);
  const [pausing, setPausing] = useState(false);
  const approvals = row.approvals;
  const people = approvals.people ?? [];
  const stepList = row.steps ?? [];
  return (
    <li className="flex flex-col gap-3 px-4 py-3" data-testid={`sequence-row-${row.id}`}>
      <div className="grid gap-3 md:grid-cols-[minmax(0,2.2fr)_minmax(0,1fr)_minmax(0,0.8fr)_minmax(0,1.2fr)_minmax(0,1.6fr)_auto]">
        <Fact label="Sequence · this period">
          <p className="font-medium">{row.name}</p>
          <p>
            <span className="text-fg-muted">This period: </span><span className={`font-medium ${HEAD_COLOUR[row.state] ?? ""}`}>{row.headline}</span> {row.sentence}
          </p>
          {row.channel_note ? <p className="text-xs text-amber-700 dark:text-amber-400">{row.channel_note}</p> : null}
          <p className="text-xs text-fg-muted">{[row.owner?.name, row.period_start ? `period of ${formatDate(row.period_start)}` : null].filter(Boolean).join(" · ")}</p>
        </Fact>
        <Fact label="How often">
          <p>{row.how_often ?? "Not set"}</p>
          <Link className="text-xs text-brand underline" to={CONTROL_PANEL_PATH}>{row.how_often_from_channel ? "set in Control panel" : "set it in the Control panel"}</Link>
        </Fact>
        <Fact label="Next piece">{row.next_piece ? formatDate(row.next_piece) : "None scheduled"}</Fact>
        <Fact label="Approvals">
          <p>{people.length ? people.join(", then ") : "Nobody named"}</p>
          {approvals.note ? <p className="text-xs text-fg-muted">{approvals.note}</p> : null}
          <Link className="text-xs text-brand underline" to={APPROVAL_SETTINGS_PATH}>{approvals.source === "approval_settings" ? "from Approval settings" : "this sequence's own approver"}</Link>
        </Fact>
        <Fact label="Where it is">
          <ProgressStrip steps={stepList} />
          <p className="mt-1 text-xs text-fg-muted">
            {row.step_total ? `Step ${row.step_position || row.step_total} of ${row.step_total}${row.step_label ? ` · ${row.step_label}` : ""}` : "No steps yet"}
            {stepList.length ? (
              <button type="button" className="ml-2 text-brand underline" aria-expanded={steps} onClick={() => setSteps((open) => !open)}>
                All steps
              </button>
            ) : null}
          </p>
        </Fact>
        <div className="flex flex-col items-stretch gap-1.5">
          {row.action && row.can_take_action ? (
            <Button variant="primary" size="sm" asChild>
              <Link to={takeActionPath(row.action)}>Take action</Link>
            </Button>
          ) : row.action ? (
            <Button size="sm" asChild>
              <Link to={takeActionPath(row.action)}>View the piece</Link>
            </Button>
          ) : null}
          {row.can_edit ? (
            <Button size="sm" onClick={onEdit} aria-label={`Edit ${row.name}`}>
              <Pencil /> Edit
            </Button>
          ) : null}
        </div>
      </div>
      {steps ? (
        <div className="flex flex-col gap-2 border-t border-line-subtle pt-2">
          <ol className="flex flex-col gap-0.5 text-sm">
            {stepList.map((step) => (
              <li key={step.position} className={step.state === "done" ? "text-fg-muted line-through" : step.state === "current" ? "font-semibold" : ""}>
                {step.position} · {step.label}
                {step.who ? ` · ${step.who}` : ""}
              </li>
            ))}
          </ol>
          {row.run_id ? <RunStepsEditor runId={row.run_id} canEdit={row.can_edit ?? false} /> : null}
          {pausing ? (
            <div className="flex flex-wrap items-center gap-2 text-sm">
              <span>No new pieces are made until you resume. Pieces already made are not changed.</span>
              <Button size="sm" onClick={() => { setPausing(false); onPause(); }}>Pause</Button>
              <Button size="sm" variant="ghost" onClick={() => setPausing(false)}>Cancel</Button>
            </div>
          ) : (
            <div className="flex gap-2">
              {row.can_edit ? <Button size="sm" onClick={onEdit}>Edit sequence</Button> : null}
              {row.can_edit && row.state !== "paused" && row.group !== "hidden" ? <Button size="sm" onClick={() => setPausing(true)}>Pause</Button> : null}
            </div>
          )}
        </div>
      ) : null}
    </li>
  );
}
