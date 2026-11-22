import { Card, Tag } from "@/shared/ui";
import { dayTime } from "./fmt";
import type { RunRow } from "./organicApi";

const CHIP: Record<string, readonly [string, "green" | "amber" | "red" | "blue" | "gray"]> = { done: ["Done", "green"], partial: ["Partial", "amber"], needs_input: ["Needs input", "red"], failed: ["Failed", "red"], running: ["Running", "blue"] };
/** Never throws on a status this screen does not know: the status as given, in grey. */
const chip = (status: string) => CHIP[status] ?? ([status || "Unknown", "gray"] as const);

/** Runs: when, the result in the API's own words (a refusal says so, with nothing spent), and what to do. */
export function RunsTable({ title, runs, withWhat }: { title: string; runs: RunRow[]; withWhat?: boolean }) {
  return (
    <Card aria-label={title} className="flex flex-col gap-3 p-4">
      <h2 className="text-base font-semibold">{title}</h2>
      {runs.length === 0 ? <p className="text-sm text-fg-muted">No runs yet.</p> : (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[44rem] text-left text-sm">
            <thead className="text-xs text-fg-muted"><tr><th className="py-2 pr-3">When</th>{withWhat ? <th className="pr-3">What was checked</th> : null}<th className="pr-3">Result</th><th>What to do</th></tr></thead>
            <tbody>
              {runs.map((r) => (
                <tr key={r.id} className="border-t border-line-subtle align-top">
                  <td className="whitespace-nowrap py-2 pr-3">{dayTime(r.at)}</td>
                  {withWhat ? <td className="pr-3">{r.what}</td> : null}
                  <td className="pr-3"><Tag color={chip(r.status)[1]}>{chip(r.status)[0]}</Tag> <span className="break-words">{r.message}</span>{r.status === "partial" ? <span className="mt-1 block text-fg-muted">Re-run with fewer pages.</span> : null}</td>
                  <td className="break-words">{r.what_to_do}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Card>
  );
}
