import { useState } from "react";

import { Button, Skeleton } from "@/shared/ui";
import { AddGoalForm } from "./AddGoalForm";
import { day } from "./goalFormat";
import { GoalRow } from "./GoalParts";
import { type Person, useChannelGoals } from "./goalsApi";
import { LoadFailed } from "../NoAccess";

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
        {output.new_flow ? " Slots are made once this channel is set up and approved." : " The new flow is off for this channel, so no slots are made."}
      </p>
    </section>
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
        {adding ? <AddGoalForm fixed={{ level: "channel", applies_to: channelId }} people={people} onDone={() => setAdding(false)} /> : null}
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
