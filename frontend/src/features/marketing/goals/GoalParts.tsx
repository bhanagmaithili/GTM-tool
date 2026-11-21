import { useState } from "react";

import { Button, Field, Input, Select, Textarea, toast } from "@/shared/ui";
import { day, problem } from "./goalFormat";
import { type Goal, useArchiveGoal, useChangeTarget, useGoalOptions } from "./goalsApi";

function History({ goal }: { goal: Goal }) {
  return (
    <ul aria-label={`Target history of ${goal.metric_label}`} className="flex flex-col gap-0.5 text-xs text-fg-muted">
      {[...goal.history].reverse().map((t) => (
        <li key={`${t.effective_from}-${t.at}`}>
          {t.target} from {day(t.effective_from)}
          {t.reason ? `: ${t.reason}` : ""}
          {t.by ? ` (${t.by.name})` : ""}
        </li>
      ))}
    </ul>
  );
}

function ChangeTarget({ goal, onDone }: { goal: Goal; onDone: () => void }) {
  const options = useGoalOptions().data;
  const change = useChangeTarget();
  const [target, setTarget] = useState("");
  const [from, setFrom] = useState("period_start");
  const [chosen, setChosen] = useState("");
  const [reason, setReason] = useState("");
  const ready = target.trim() !== "" && !Number.isNaN(Number(target)) && (from !== "date" || chosen !== "");
  return (
    <form
      aria-label="Change target"
      className="flex flex-col gap-2 rounded border border-line-subtle p-3"
      onSubmit={(e) => {
        e.preventDefault();
        change.mutate(
          { goalId: goal.id, body: { target: Number(target), effective_from: from, effective_date: from === "date" ? chosen : null, reason: reason.trim() || undefined } },
          { onSuccess: () => { toast.success("Target changed. Earlier periods keep the old one."); onDone(); }, onError: (err) => toast.error(problem(err, "Couldn't change the target.")) },
        );
      }}
    >
      <Field label="New target"><Input type="number" min={0} value={target} onChange={(e) => setTarget(e.target.value)} /></Field>
      <Field label="Effective from">
        <Select value={from} onChange={(e) => setFrom(e.target.value)}>
          {Object.entries(options?.effective_from ?? { period_start: "Start of the current period", today: "Today", date: "A date I choose" }).map(([v, label]) => <option key={v} value={v}>{label}</option>)}
        </Select>
      </Field>
      {from === "date" ? <Field label="Date"><Input type="date" value={chosen} onChange={(e) => setChosen(e.target.value)} /></Field> : null}
      <Field label="Reason"><Textarea rows={2} value={reason} onChange={(e) => setReason(e.target.value)} /></Field>
      <p className="text-xs text-fg-muted">Earlier periods keep the target that applied then. The latest target is the one used from its date.</p>
      <span className="flex gap-2">
        <Button size="sm" type="submit" disabled={!ready || change.isPending}>Save target</Button>
        <Button size="sm" variant="ghost" type="button" onClick={onDone}>Cancel</Button>
      </span>
    </form>
  );
}

/** One goal: its target now, the colour thresholds, its history, and Change target / Archive. */
export function GoalRow({ goal, canEdit, showApplies = false }: { goal: Goal; canEdit: boolean; showApplies?: boolean }) {
  const [open, setOpen] = useState(false);
  const archive = useArchiveGoal();
  return (
    <li className="flex flex-col gap-1 py-2">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <span className="text-sm text-fg">
          {showApplies ? <span className="text-fg-muted">{goal.applies_to}: </span> : null}<strong>{goal.metric_label}</strong>: {goal.target ?? "no target yet"} · {goal.measured_label.toLowerCase()}
          {goal.by_date ? ` ${day(goal.by_date)}` : ""} · {goal.owner.name}
        </span>
        {canEdit ? (
          <span className="flex gap-2">
            <Button size="sm" variant="secondary" onClick={() => setOpen(!open)}>Change target</Button>
            <Button size="sm" variant="ghost" disabled={archive.isPending} onClick={() => { if (window.confirm("Archive this goal? It keeps its history and leaves the Goals page.")) archive.mutate(goal.id, { onError: (e) => toast.error(problem(e, "Couldn't archive.")) }); }}>Archive</Button>
          </span>
        ) : null}
      </div>
      <p className="text-xs text-fg-muted">Red below {goal.red_below}%, orange below {goal.orange_below}%, green from there.</p>
      <History goal={goal} />
      {open ? <ChangeTarget goal={goal} onDone={() => setOpen(false)} /> : null}
    </li>
  );
}

