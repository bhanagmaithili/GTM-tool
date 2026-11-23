import { useState } from "react";
import { Link } from "react-router-dom";

import { Button, Card, Select, SearchInput, Tag } from "@/shared/ui";
import { BODY, cell, HEAD, ROW, TABLE } from "./stack";
import { Notice } from "./Notice";
import { Outcome } from "./Outcome";
import { failed, type Said } from "./said";
import { type Finding, useFindingAction } from "./organicApi";
import { day } from "./fmt";
import { fixedOn, hiddenBelow, noFindings } from "./words";

const SEV = { high: ["High", "red"], medium: ["Medium", "amber"], low: ["Low", "gray"] } as const;
const WEBSITE_FIX = "Website fix made: it is a draft piece in Pieces. Nothing was published or sent.";
const ALREADY = "Already made: this finding has a Website fix. Open it from the row.";
const DONE: Record<string, (out: { piece_id?: string; piece_url?: string; already?: boolean; message?: string; task_url?: string | null }) => Said> = {
  fix: (o) => ({ tone: "ok", text: "Task made for the fix owner.", to: o.task_url ?? "/marketing/my-day", link: "Open task" }),
  "add-to-plan": (o) => ({ tone: "ok", text: o.already ? ALREADY : WEBSITE_FIX, to: o.piece_url ?? (o.piece_id ? `/marketing/pieces/${o.piece_id}` : undefined), link: "Open Website fix" }),
  ignore: () => ({ tone: "ok", text: "Ignored. It stays quiet unless the problem changes." }),
  "confirm-fixed": () => ({ tone: "ok", text: "Confirmed fixed. Thank you." }),
  "still-wrong": () => ({ tone: "ok", text: "Marked still wrong. It is open again and its task was reopened." }),
};
const RANK: Record<string, number> = { low: 0, medium: 1, high: 2 };
const CAP = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);
/** The severity setting the hidden findings sit below, when the API does not say: hidden Medium ones mean High, else the default Medium. */
const inferred = (hidden: string[]) => (hidden.includes("medium") ? "high" : "medium");

/** Findings: what is wrong, on which page, in order of weight. Fix it, Add to Plan, Ignore, Confirm fixed and It is still wrong are buttons a person presses; a refusal is shown right here in the API's words. */
export function FindingsTable({ findings, hiddenCount, threshold, pages, lastRunAt }: { findings: Finding[]; hiddenCount: number; threshold: string; pages: number | null; lastRunAt: string | null }) {
  const act = useFindingAction();
  const [atLeast, setAtLeast] = useState<string | null>(null); // null = follow the channel's threshold ("Medium and above" by default, as in the mock)
  const [status, setStatus] = useState("open");
  const [search, setSearch] = useState("");
  const [showHidden, setShowHidden] = useState(false);
  const [said, setSaid] = useState<Said | null>(null);
  const level = atLeast ?? (threshold || inferred(findings.filter((f) => f.hidden_below_threshold).map((f) => f.severity)));
  const visible = findings.filter((f) => showHidden || !f.hidden_below_threshold);
  const shown = visible.filter((f) => (RANK[f.severity] ?? 3) >= (RANK[level] ?? 0) && (status === "" || (status === "check" ? f.status === "fixed" && f.flag === "please_check" : f.status === status)) && (f.page ?? "").toLowerCase().includes(search.toLowerCase()));
  const below = visible.filter((f) => (RANK[f.severity] ?? 3) < (RANK[level] ?? 0) && (status === "" || (status === "check" ? f.status === "fixed" && f.flag === "please_check" : f.status === status)) && (f.page ?? "").toLowerCase().includes(search.toLowerCase())).length; // what the severity filter alone is hiding
  const hiddenLow = findings.filter((f) => f.hidden_below_threshold).map((f) => f.severity)[0] ?? "low";
  const press = async (f: Finding, what: string) => {
    setSaid(null);
    try {
      const out = await act.mutateAsync(`/findings/${f.id}/${what}`);
      setSaid(DONE[what]?.(out) ?? { tone: "ok", text: "Done." });
    } catch (error) {
      setSaid(failed(error));
    }
  };
  const btn = (f: Finding, what: string, label: string, ghost = false) => <Button key={what} variant={ghost ? "ghost" : "secondary"} disabled={act.isPending} onClick={() => void press(f, what)}>{label}</Button>;
  return (
    <Card aria-label="Findings" className="flex flex-col gap-3 p-4">
      <h2 className="text-base font-semibold">Findings</h2>
      <div className="flex flex-wrap items-center gap-2">
        <label className="flex items-center gap-1 text-sm">Severity <Select value={level} onChange={(e) => setAtLeast(e.target.value)}><option value="high">High</option><option value="medium">Medium and above</option><option value="low">Low and above</option></Select></label>
        <label className="flex items-center gap-1 text-sm">Status <Select value={status} onChange={(e) => setStatus(e.target.value)}><option value="open">Open</option><option value="check">Please check</option><option value="fixed">Fixed</option><option value="dismissed">Ignored</option><option value="">All</option></Select></label>
        <SearchInput aria-label="Search pages" placeholder="Search pages" value={search} onChange={setSearch} />
      </div>
      {hiddenCount > 0 && !showHidden ? <Notice tone="info">{hiddenBelow(hiddenCount, hiddenLow, CAP(threshold || inferred(findings.filter((f) => f.hidden_below_threshold).map((f) => f.severity))))} <button type="button" className="underline" onClick={() => { setShowHidden(true); setAtLeast("low"); }}>Show them</button></Notice> : null}
      <Outcome said={said} />
      {findings.length === 0 && pages !== null && lastRunAt ? <Notice tone="ok">{noFindings(pages, day(lastRunAt))}</Notice> : null}
      {shown.length === 0 && findings.length > 0 ? <p className="text-sm text-fg-muted">No findings match these filters.</p> : null}
      {shown.length === 0 && below > 0 ? <Notice tone="info">{below} finding{below === 1 ? " is" : "s are"} below {CAP(level)} and hidden.</Notice> : null}
      {shown.length > 0 ? (
        <div className="overflow-x-auto">
          <table className={TABLE}>
            <thead className={HEAD}><tr><th className="py-2 pr-3">Severity</th><th className="pr-3">Page</th><th className="pr-3">What is wrong</th><th className="pr-3">First seen</th><th className="pr-3">Status</th><th>What do you want to do?</th></tr></thead>
            <tbody className={BODY}>
              {shown.map((f) => (
                <tr key={f.id} className={ROW}>
                  <td data-label="Severity" className={cell("")}><Tag color={(SEV[f.severity] ?? ["", "gray"])[1]}>{(SEV[f.severity] ?? [f.severity, "gray"])[0]}</Tag></td><td data-label="Page" className={cell("break-all")}>{f.page ?? "No page named"}</td>
                  <td data-label="What is wrong" className={cell("break-words")}>{f.detail}{f.note ? <span className="mt-1 block text-fg-muted">{f.note}</span> : null}</td><td data-label="First seen" className={cell("whitespace-nowrap")}>{day(f.first_seen)}</td>
                  <td data-label="Status" className={cell("")}>{f.status === "fixed" ? <><Tag color="green">Fixed</Tag>{f.flag === "please_check" ? <span className="mt-1 block text-xs">{f.fixed_on ? fixedOn(day(f.fixed_on)) : "Fixed: please check."}</span> : null}</> : f.status === "dismissed" ? <Tag>Ignored</Tag> : <><Tag color="amber">Open</Tag>{f.task_due ? <span className="mt-1 block text-xs text-fg-muted">task due {day(f.task_due)}</span> : null}</>}</td>
                  <td data-label="" className={cell("")}>
                    <div className="flex flex-wrap gap-2">
                      {f.status === "open" ? <>{f.task_id ? <Link className="inline-flex h-8 items-center text-brand underline" to={f.task_url ?? "/marketing/my-day"}>Open task</Link> : btn(f, "fix", "Fix it (make a task)")}{f.piece_url ? <Link className="inline-flex h-8 items-center text-brand underline" to={f.piece_url}>Open Website fix</Link> : btn(f, "add-to-plan", "Add to Plan")}{btn(f, "ignore", "Ignore", true)}</> : null}
                      {f.status !== "open" && f.piece_url ? <Link className="inline-flex h-8 items-center text-brand underline" to={f.piece_url}>Open Website fix</Link> : null}
                      {f.status === "fixed" && f.flag === "please_check" ? <>{btn(f, "confirm-fixed", "Confirm fixed")}{btn(f, "still-wrong", "It is still wrong")}</> : null}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
      <p className="text-sm text-fg-muted">Fix it makes one task for the fix owner. Add to Plan makes a Website fix piece in the content flow. Ignore keeps the finding quiet unless the problem changes. Re-check is the next weekly run: a problem that is gone is marked Fixed and flagged "Please check".</p>
    </Card>
  );
}
