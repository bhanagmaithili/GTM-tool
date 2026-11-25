import { useChannelTemplate } from "../sections/useChannelTemplate";

type Row = { stage: string; label: string; agent?: string | null; kind: "real" | "stub" | "none" | "by_hand" };

/** Under Workflow steps, after a save: per stage the SAVED steps have, the agent each would bind to, read from the same code that binds them. Read only; nothing runs. A stage with no agent named says so in red instead of hiding it. */
export function StepsPreflight({ channelId }: { channelId: string }) {
  const { view } = useChannelTemplate(channelId);
  const rows = ((view as { step_preflight?: Row[] } | undefined)?.step_preflight ?? []) as Row[];
  const notes = ((view as { step_notes?: string[] } | undefined)?.step_notes ?? []) as string[];
  if (!rows.length) return null;
  return (
    <ul aria-label="Agents each stage would use" data-testid="steps-preflight" className="mt-3 flex flex-col gap-0.5 rounded-md border border-line-subtle p-2 text-xs">
      <li className="text-fg-muted">As saved, stage by stage:</li>
      {rows.map((r) => (
        <li key={r.stage} className="flex flex-wrap items-center gap-2">
          <span className="w-16 text-fg-muted">{r.label}</span>
          {r.agent ? <span className="break-all font-medium">{r.agent}{r.kind === "stub" ? " (test stub)" : ""}</span> : <span className={r.kind === "none" ? "text-danger" : "text-fg-muted"}>{r.kind === "none" ? "No agent named: this stage would be refused" : "Done by hand"}</span>}
        </li>
      ))}
      {notes.map((note) => (
        <li key={note} className="text-warning" data-testid="steps-note">
          {note}
        </li>
      ))}
    </ul>
  );
}
