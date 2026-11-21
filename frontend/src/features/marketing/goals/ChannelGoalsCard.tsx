import { useState } from "react";

import { isApiError } from "@/shared/api/http";
import { Button, Field, Input, Select, Skeleton, Textarea, toast } from "@/shared/ui";
import { type Goal, type Person, useAddGoal, useArchiveGoal, useChangeTarget, useChannelGoals, useGoalOptions } from "./goalsApi";
import { LoadFailed } from "../NoAccess";

const problem = (error: unknown, fallback: string) => (isApiError(error) ? error.message : fallback);
const day = (value: string) => new Date(`${value}T00:00:00`).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" });

function OutputBlock({ output }: { output: NonNullable<ReturnType<typeof useChannelGoals>["data"]>["output"] }) {
  const parts = [
    output.label ?? "Not set yet",
    output.publish_days.length ? `on ${output.publish_days.join(", ")}` : null,
    output.create_ahead_weeks ? `slots made ${output.create_ahead_weeks} ${output.create_ahead_weeks === 1 ? "week" : "weeks"} ahead` : null,
    output.starts_on ? `from ${day(output.starts_on)}` : null,
    output.ends_on ? `until ${day(output.ends_on)}` : null,
  ].filter(Boolean);
  return (
    <section aria-label="Output goal" className="flex flex-col gap-1 border-b border-line-subtle pb-3">
      <h3 className="text-sm font-medium text-fg">Output goal</h3>
      <p className="text-sm text-fg">{parts.join(" · ")}</p>
      <p className="text-xs text-fg-muted">
        How much this channel makes. It is set in the setup's Output goal and schedule section and it plans the empty slots in Plan; it is not a result goal.
        {output.new_flow ? " The new flow is on, so slots are made." : " The new flow is off for this channel, so no slots are made."}
      </p>
    </section>
  );
}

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

function GoalRow({ goal, canEdit }: { goal: Goal; canEdit: boolean }) {
  const [open, setOpen] = useState(false);
  const archive = useArchiveGoal();
  return (
    <li className="flex flex-col gap-1 py-2">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <span className="text-sm text-fg">
          <strong>{goal.metric_label}</strong>: {goal.target ?? "no target yet"} · {goal.measured_label.toLowerCase()}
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

function AddGoal({ channelId, people, onDone }: { channelId: string; people: Person[]; onDone: () => void }) {
  const options = useGoalOptions().data;
  const add = useAddGoal(channelId);
  const [metric, setMetric] = useState("");
  const [target, setTarget] = useState("");
  const [measured, setMeasured] = useState("");
  const [byDate, setByDate] = useState("");
  const [from, setFrom] = useState("period_start");
  const [owner, setOwner] = useState("");
  const ready = metric && target.trim() !== "" && !Number.isNaN(Number(target)) && measured && owner && (measured !== "date" || byDate);
  return (
    <form
      aria-label="Add a goal"
      className="flex flex-col gap-2 rounded border border-line-subtle p-3"
      onSubmit={(e) => {
        e.preventDefault();
        add.mutate(
          { level: "channel", applies_to: channelId, metric, target: Number(target), measured, by_date: measured === "date" ? byDate : null, effective_from: from, owner_user_id: owner },
          { onSuccess: () => { toast.success("Goal added"); onDone(); }, onError: (err) => toast.error(problem(err, "Couldn't add the goal.")) },
        );
      }}
    >
      <Field label="Metric">
        <Select value={metric} onChange={(e) => setMetric(e.target.value)}>
          <option value="">Choose a metric</option>
          {Object.entries(options?.metrics ?? {}).map(([v, label]) => <option key={v} value={v}>{label}</option>)}
        </Select>
      </Field>
      <p className="text-xs text-fg-muted">Results only. Pieces per period is the output goal above.</p>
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
          {people.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
        </Select>
      </Field>
      <span className="flex gap-2">
        <Button size="sm" type="submit" disabled={!ready || add.isPending}>Add goal</Button>
        <Button size="sm" variant="ghost" type="button" onClick={onDone}>Cancel</Button>
      </span>
    </form>
  );
}

/** The channel page's goals: the output goal (read only, set in the setup) and the result goals (the same records the Goals page shows), plus the higher-level goals that count this channel. */
export function ChannelGoalsCard({ channelId, people, canEdit = true }: { channelId: string; people: Person[]; canEdit?: boolean }) {
  const goals = useChannelGoals(channelId);
  const [adding, setAdding] = useState(false);
  if (goals.isPending) return <Skeleton className="h-24 w-full" />;
  if (goals.isError || !goals.data) return <LoadFailed error={goals.error} title="Couldn't load the goals." />;
  const { output, channel_goals: own, counts_toward: higher } = goals.data;
  return (
    <div className="flex flex-col gap-3 px-4 py-3">
      <OutputBlock output={output} />
      <section aria-label="Result goals" className="flex flex-col gap-1">
        <div className="flex items-center justify-between">
          <h3 className="text-sm font-medium text-fg">Result goals</h3>
          {canEdit && !adding ? <Button size="sm" variant="secondary" onClick={() => setAdding(true)}>Add a goal</Button> : null}
        </div>
        <p className="text-xs text-fg-muted">What this channel should achieve. Each goal is one record, shared with the Goals page: a change in either place shows in both.</p>
        {own.length ? <ul className="divide-y divide-line-subtle">{own.map((g) => <GoalRow key={g.id} goal={g} canEdit={canEdit} />)}</ul> : <p className="text-sm text-fg-muted">No result goals yet.</p>}
        {adding ? <AddGoal channelId={channelId} people={people} onDone={() => setAdding(false)} /> : null}
      </section>
      <section aria-label="Goals counting toward this channel" className="flex flex-col gap-1">
        <h3 className="text-sm font-medium text-fg">Higher-level goals that count this channel</h3>
        <p className="text-xs text-fg-muted">Each is its own target, measured on every channel under it. It is not the sum of the channel goals{goals.data.category ? `; this channel is in ${goals.data.category}` : ""}.</p>
        {higher.length ? (
          <ul className="flex flex-col gap-0.5 text-sm text-fg">
            {higher.map((g) => <li key={g.id}>{g.applies_to}: {g.metric_label}, {g.target ?? "no target yet"} {g.measured_label.toLowerCase()} · {g.owner.name}</li>)}
          </ul>
        ) : <p className="text-sm text-fg-muted">None.</p>}
      </section>
    </div>
  );
}
