import { useListContentLoadByChannel, useListRunsInProgress } from "@/shared/api/generated/content/content";
import { formatDate } from "@/shared/lib/format";
import { Tag } from "@/shared/ui";
import { STATUS } from "../review/pieces";
import { stepLabel } from "./sequences";

/** The periods still in progress, late ones first: which step each is at ("Step 2 of 4"), who has it, and where its draft piece is. A step past its day is also an overdue task in its person's My day. */
export function RunsInProgress({ onOpen }: { onOpen: (sequenceId: string) => void }) {
  const runs = useListRunsInProgress({ query: { staleTime: 60_000 } });
  const load = useListContentLoadByChannel({ query: { staleTime: 60_000 } });
  const rows = runs.data ?? [];
  const busy = (load.data ?? []).filter((row) => row.due_items > 0);
  if (rows.length === 0 && busy.length === 0) return null;
  return (
    <section aria-label="Runs in progress" className="flex flex-col gap-3 rounded-lg border border-line bg-surface p-3">
      <h2 className="text-sm font-medium">Runs in progress</h2>
      {busy.length > 0 ? (
        <ul aria-label="Due by channel" className="flex flex-wrap gap-2 text-sm">
          {busy.map((row) => (
            <li key={`${row.program}|${row.channel}`} className="rounded-md border border-line-subtle px-2 py-1">
              {row.channel ?? row.program ?? "No channel"}: {row.due_items} due{row.overdue_items > 0 ? `, ${row.overdue_items} late` : ""}
            </li>
          ))}
        </ul>
      ) : null}
      {rows.length === 0 ? (
        <p className="text-sm text-fg-muted">No period is waiting on a step.</p>
      ) : (
        <ul className="flex flex-col divide-y divide-line-subtle">
          {rows.map((run) => {
            const piece = run.piece_status ? (STATUS[run.piece_status] ?? { label: run.piece_status, color: "gray" as const }) : null;
            return (
              <li key={run.run_id}>
                <button type="button" onClick={() => onOpen(run.sequence_id)} className="flex w-full flex-col gap-1 py-2 text-left hover:bg-surface-raised focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none">
                  <span className="flex flex-wrap items-center gap-2">
                    <span className="font-medium">{run.sequence_name}</span>
                    <span className="text-sm text-fg-muted">period of {formatDate(run.period_start)}</span>
                    <Tag color={run.overdue ? "red" : "blue"}>
                      Step {run.step_position} of {run.step_total}
                    </Tag>
                    {run.overdue ? <Tag color="red">{run.days_late} day{run.days_late === 1 ? "" : "s"} late</Tag> : null}
                  </span>
                  <span className="text-sm text-fg-muted">
                    {run.step_label || stepLabel(run.step_kind)}
                    {run.due_on ? ` · due ${formatDate(run.due_on)}` : ""}
                    {run.owner ? ` · ${run.owner.name}` : ""}
                    {run.channel ? ` · ${run.channel}` : ""}
                    {piece ? ` · piece: ${piece.label}` : ""}
                    {run.agent_message ? ` · ${run.agent_message}` : ""}
                  </span>
                </button>
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}
