import { useState } from "react";

import { Button, Field, Input, Select, toast } from "@/shared/ui";
import { problem } from "./goalFormat";
import { type Person, useAddGoal, useGoalOptions } from "./goalsApi";

type Level = "motion" | "category" | "channel";

/** Add a goal. On a channel page the level and the channel are fixed (``fixed``); on the Goals page the person chooses the level and what it applies to. */
export function AddGoalForm({ fixed, people, onDone }: { fixed?: { level: Level; applies_to: string }; people?: Person[]; onDone: () => void }) {
  const options = useGoalOptions().data;
  const add = useAddGoal();
  const [level, setLevel] = useState<Level | "">(fixed?.level ?? "");
  const [applies, setApplies] = useState(fixed?.applies_to ?? "");
  const [metric, setMetric] = useState("");
  const [target, setTarget] = useState("");
  const [measured, setMeasured] = useState("");
  const [byDate, setByDate] = useState("");
  const [from, setFrom] = useState("period_start");
  const [owner, setOwner] = useState("");
  const owners = people ?? options?.people ?? [];
  const ready = level && applies && metric && target.trim() !== "" && !Number.isNaN(Number(target)) && measured && owner && (measured !== "date" || byDate);
  return (
    <form
      aria-label="Add a goal"
      className="flex flex-col gap-2 rounded border border-line-subtle p-3"
      onSubmit={(e) => {
        e.preventDefault();
        if (!level) return;
        add.mutate(
          { level, applies_to: applies, metric, target: Number(target), measured, by_date: measured === "date" ? byDate : null, effective_from: from, owner_user_id: owner },
          { onSuccess: () => { toast.success("Goal added"); onDone(); }, onError: (err) => toast.error(problem(err, "Couldn't add the goal.")) },
        );
      }}
    >
      {fixed ? null : (
        <>
          <Field label="Level">
            <Select value={level} onChange={(e) => { setLevel(e.target.value as Level | ""); setApplies(""); }}>
              <option value="">Choose a level</option>
              {(options?.levels ?? []).map((l) => <option key={l} value={l}>{l.charAt(0).toUpperCase() + l.slice(1)}</option>)}
            </Select>
          </Field>
          <Field label="Applies to">
            <Select value={applies} disabled={!level} onChange={(e) => setApplies(e.target.value)}>
              <option value="">Choose</option>
              {(level ? options?.applies[level] ?? [] : []).map((c) => <option key={c.value} value={c.value}>{c.label}</option>)}
            </Select>
          </Field>
        </>
      )}
      <Field label="Metric">
        <Select value={metric} onChange={(e) => setMetric(e.target.value)}>
          <option value="">Choose a metric</option>
          {Object.entries(options?.metrics ?? {}).map(([v, label]) => <option key={v} value={v}>{label}</option>)}
        </Select>
      </Field>
      <p className="text-xs text-fg-muted">Results only. Pieces per period is a channel's output goal, set on the channel.</p>
      <Field label="Target"><Input type="number" min={0} value={target} onChange={(e) => setTarget(e.target.value)} /></Field>
      <Field label="Measured">
        <Select value={measured} onChange={(e) => setMeasured(e.target.value)}>
          <option value="">Choose</option>
          {Object.entries(options?.measured ?? {}).map(([v, label]) => <option key={v} value={v}>{label}</option>)}
        </Select>
      </Field>
      {measured === "date" ? <Field label="By date"><Input type="date" value={byDate} onChange={(e) => setByDate(e.target.value)} /></Field> : null}
      <Field label="Effective from">
        <Select value={from} onChange={(e) => setFrom(e.target.value)}>
          {Object.entries(options?.effective_from ?? {}).filter(([v]) => v !== "date").map(([v, label]) => <option key={v} value={v}>{label}</option>)}
        </Select>
      </Field>
      <Field label="Owner">
        <Select value={owner} onChange={(e) => setOwner(e.target.value)}>
          <option value="">Choose an owner</option>
          {owners.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
        </Select>
      </Field>
      <span className="flex gap-2">
        <Button size="sm" type="submit" disabled={!ready || add.isPending}>Add goal</Button>
        <Button size="sm" variant="ghost" type="button" onClick={onDone}>Cancel</Button>
      </span>
    </form>
  );
}
