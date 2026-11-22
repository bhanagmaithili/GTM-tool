import { Tag } from "@/shared/ui";

/** One input an audit or monitor needs and where the CRM gets it. `state` is "ready" only when the CRM can send it now; "missing" when its source has nothing; "to_build" when the builder is not there yet. Anything but ready does not pass. */
export type PreflightRow = { key: string; input: string; source: string; state: "ready" | "missing" | "to_build"; detail?: string | null; section?: string | null };

const WORD = { ready: { label: "Ready", color: "green" }, missing: { label: "Missing", color: "red" }, to_build: { label: "To build", color: "amber" } } as const;

/** One status per row: a row whose detail says it was "Not checked yet" (the run has not looked at that input) is neutral grey "Not checked", never the amber "To build", which is only for a module that does not exist yet. Missing stays red, Ready green. */
export const chipOf = (r: Pick<PreflightRow, "state" | "detail">): { label: string; color: "green" | "red" | "amber" | "gray" } =>
  r.state !== "ready" && (r.detail ?? "").trim().toLowerCase().startsWith("not checked yet") ? { label: "Not checked", color: "gray" } : WORD[r.state] ?? WORD.to_build;

/** What the agent is sent, input by input, read only: the input, where the CRM gets it, and whether it is ready. A run is refused, with the reason on this page, while any row is not ready; a dry run shows the exact list before the first real run. Nothing here runs or sends anything. */
export function PreflightTable({ title, rows, footnote }: { title: string; rows: PreflightRow[]; footnote?: string }) {
  if (!rows.length) return null;
  return (
    <div className="flex min-w-0 flex-col gap-1.5" data-testid="preflight">
      <h3 className="text-sm font-semibold text-fg">{title}</h3>
      <div className="overflow-x-auto">
        <table className="w-full border-collapse text-xs">
          <thead>
            <tr className="text-left text-fg-muted"><th className="border-b border-line-subtle py-1.5 pr-3 font-semibold">Input the agent needs</th><th className="border-b border-line-subtle py-1.5 pr-3 font-semibold">Where the CRM gets it</th><th className="border-b border-line-subtle py-1.5 font-semibold">Ready</th></tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.key} className="align-top">
                <td className="border-b border-line-subtle py-1.5 pr-3 break-words">{r.input}</td>
                <td className="border-b border-line-subtle py-1.5 pr-3 break-words text-fg-muted">{r.source}{r.detail ? <span className="block text-fg-subtle">{r.detail}</span> : null}</td>
                <td className="border-b border-line-subtle py-1.5"><Tag color={chipOf(r).color}>{chipOf(r).label}</Tag></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {footnote ? <p className="text-xs text-fg-muted">{footnote}</p> : null}
    </div>
  );
}
