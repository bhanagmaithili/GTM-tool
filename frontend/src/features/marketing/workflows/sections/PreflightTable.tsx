import { Tag } from "@/shared/ui";

/** One input an audit or monitor needs and where the CRM gets it. `ready` is "ready" only when the builder for it exists and the CRM can send it; otherwise "to_build". */
export type PreflightRow = { key: string; input: string; source: string; ready: "ready" | "to_build"; detail?: string | null; section?: string | null };

/** What the agent is sent, input by input, read only: the input, where the CRM gets it, and whether it is ready. A run is refused, with the reason on this page, while any row is not ready; a dry run shows the exact list before the first real run. Nothing here runs or sends anything. */
export function PreflightTable({ title, rows, footnote }: { title: string; rows: PreflightRow[]; footnote?: string }) {
  if (!rows.length) return null;
  return (
    <div className="flex min-w-0 flex-col gap-1.5" data-testid="preflight">
      <h3 className="text-sm font-semibold text-fg">{title}</h3>
      <div className="overflow-x-auto">
        <table className="w-full min-w-[28rem] border-collapse text-xs">
          <thead>
            <tr className="text-left text-fg-muted"><th className="border-b border-line-subtle py-1.5 pr-3 font-semibold">Input the agent needs</th><th className="border-b border-line-subtle py-1.5 pr-3 font-semibold">Where the CRM gets it</th><th className="border-b border-line-subtle py-1.5 font-semibold">Ready</th></tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.key} className="align-top">
                <td className="border-b border-line-subtle py-1.5 pr-3 break-words">{r.input}</td>
                <td className="border-b border-line-subtle py-1.5 pr-3 break-words text-fg-muted">{r.source}{r.detail ? <span className="block text-fg-subtle">{r.detail}</span> : null}</td>
                <td className="border-b border-line-subtle py-1.5"><Tag color={r.ready === "ready" ? "green" : "amber"}>{r.ready === "ready" ? "Ready" : "To build"}</Tag></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {footnote ? <p className="text-xs text-fg-muted">{footnote}</p> : null}
    </div>
  );
}
