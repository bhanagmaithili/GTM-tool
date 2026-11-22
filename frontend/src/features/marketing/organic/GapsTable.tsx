import { useState } from "react";
import { Link } from "react-router-dom";

import { Button, Card, Select, SearchInput, Tag } from "@/shared/ui";
import { Notice } from "./Notice";
import { useGapAction, type Gap } from "./organicApi";
import { day } from "./fmt";

const ENGINES = ["ChatGPT", "Claude", "Google AI Overviews"];
const STATUS = { open: "Open", in_plan: "In Plan", ignored: "Ignored" } as const;
const say = (error: unknown) => (error instanceof Error ? error.message : "That didn't go through. Nothing was changed.");

/** Gaps: questions where a competitor is cited and Beacon is not. Add to Plan, Ignore and Reopen are buttons a person presses; a refusal is shown in the API's words right here. */
export function GapsTable({ gaps }: { gaps: Gap[] }) {
  const act = useGapAction();
  const [engine, setEngine] = useState("");
  const [status, setStatus] = useState("open");
  const [search, setSearch] = useState("");
  const [said, setSaid] = useState<{ gap: string; text: string; slot?: string | null } | null>(null);
  const shown = gaps.filter((g) => (!engine || g.engine === engine) && (!status || g.status === status) && g.prompt.toLowerCase().includes(search.toLowerCase()));
  const press = async (g: Gap, what: "add-to-plan" | "ignore" | "reopen") => {
    setSaid(null);
    try {
      await act.mutateAsync(`/gaps/${g.id}/${what}`);
    } catch (error) {
      setSaid({ gap: g.id, text: say(error), slot: g.slot_id });
    }
  };
  return (
    <Card aria-label="Gaps" className="flex flex-col gap-3 p-4">
      <h2 className="text-base font-semibold">Gaps: questions where we are not cited</h2>
      <p className="text-sm text-fg-muted">A gap is: cited for a competitor and not for Beacon (set on the channel). Add to Plan opens a slot in To plan with the gap as the theme. Nothing is created until a person presses it.</p>
      <div className="flex flex-wrap items-center gap-2">
        <label className="flex items-center gap-1 text-sm">Engine <Select value={engine} onChange={(e) => setEngine(e.target.value)}><option value="">All</option>{ENGINES.map((n) => <option key={n}>{n}</option>)}</Select></label>
        <label className="flex items-center gap-1 text-sm">Status <Select value={status} onChange={(e) => setStatus(e.target.value)}><option value="">All</option>{Object.entries(STATUS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</Select></label>
        <SearchInput aria-label="Search prompts" placeholder="Search prompts" value={search} onChange={setSearch} />
      </div>
      {said ? <Notice tone="warn">{said.text}{said.text.startsWith("Already in Plan") ? <> <Link className="underline" to="/marketing/content/plan">Open slot</Link></> : null}</Notice> : null}
      {shown.length === 0 ? <p className="text-sm text-fg-muted">{gaps.length === 0 ? "No gaps yet. They appear once the monitor has read answers and competitors are set." : "No gaps match these filters."}</p> : (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[44rem] text-left text-sm">
            <thead className="text-xs text-fg-muted"><tr><th className="py-2 pr-3">Question (prompt)</th><th className="pr-3">Engine</th><th className="pr-3">Cited instead</th><th className="pr-3">Seen</th><th className="pr-3">Status</th><th /></tr></thead>
            <tbody>
              {shown.map((g) => (
                <tr key={g.id} className="border-t border-line-subtle align-top">
                  <td className="py-2 pr-3 break-words">{g.prompt}</td><td className="pr-3">{g.engine}</td><td className="pr-3">{g.cited_instead.join(", ")}</td><td className="whitespace-nowrap pr-3">{g.seen_weeks} week{g.seen_weeks === 1 ? "" : "s"}</td>
                  <td className="pr-3"><Tag color={g.status === "open" ? "amber" : g.status === "in_plan" ? "green" : "gray"}>{g.status === "in_plan" ? `In Plan: ${day(g.slot_date)}` : g.status === "ignored" ? `Ignored${g.ignored_by ? ` by ${g.ignored_by}` : ""}` : STATUS[g.status] ?? g.status}</Tag></td>
                  <td>
                    <div className="flex flex-wrap gap-2">
                      {g.status === "open" ? <><Button disabled={act.isPending} onClick={() => void press(g, "add-to-plan")}>Add to Plan</Button><Button variant="ghost" disabled={act.isPending} onClick={() => void press(g, "ignore")}>Ignore</Button></> : null}
                      {g.status === "in_plan" ? <Link className="text-brand underline" to={g.slot_url ?? "/marketing/content/plan"}>Open slot</Link> : null}
                      {g.status === "ignored" ? <Button disabled={act.isPending} onClick={() => void press(g, "reopen")}>Reopen</Button> : null}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Card>
  );
}
