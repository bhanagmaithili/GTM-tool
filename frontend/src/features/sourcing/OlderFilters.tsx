import { useMemo } from "react";
import { useSearchParams } from "react-router-dom";

import type { OlderAccount } from "@/shared/api/generated/model";
import { formatNumber } from "@/shared/lib/format";
import { SearchInput, Select, Switch, Toolbar } from "@/shared/ui";

const NO_REP = "__none__";
const Q = "older_q";
const REP = "older_rep";
const HOT = "older_hot";

function repsOf(account: OlderAccount): string[] {
  return [account.ae, account.sdr].filter((name): name is string => Boolean(name));
}

function matches(account: OlderAccount, search: string, rep: string, hot: boolean): boolean {
  if (hot && !account.high_intent) return false;
  if (rep && !(rep === NO_REP ? !repsOf(account).length : repsOf(account).includes(rep))) return false;
  return !search || account.company.toLowerCase().includes(search) || account.domain.toLowerCase().includes(search);
}

/** Who Annie's checking with, what's hot, or one company. In the URL like the queue's filters, so a link keeps them. */
export function useOlderFilters(rows: OlderAccount[]) {
  const [params, setParams] = useSearchParams();
  const q = params.get(Q) ?? "";
  const rep = params.get(REP) ?? "";
  const hot = params.get(HOT) === "1";
  const set = (key: string, value: string | null) =>
    setParams(
      (current) => {
        const next = new URLSearchParams(current);
        if (value) next.set(key, value);
        else next.delete(key);
        return next;
      },
      { replace: true },
    );
  const search = q.trim().toLowerCase();
  const visible = useMemo(() => rows.filter((account) => matches(account, search, rep, hot)), [hot, rep, rows, search]);
  const reps = useMemo(() => {
    const counts = new Map<string, number>();
    for (const account of rows) for (const name of repsOf(account)) counts.set(name, (counts.get(name) ?? 0) + 1);
    return [...counts].sort(([one], [other]) => one.localeCompare(other));
  }, [rows]);
  const repless = rows.filter((account) => !repsOf(account).length).length;
  const hotCount = rows.filter((account) => account.high_intent).length;
  const clear = () =>
    setParams(
      (current) => {
        const next = new URLSearchParams(current);
        [Q, REP, HOT].forEach((key) => next.delete(key));
        return next;
      },
      { replace: true },
    );
  const bar = (
    <Toolbar className="border-b">
      <SearchInput value={q} onChange={(value) => set(Q, value)} placeholder="Company or domain" aria-label="Search older accounts" className="w-full sm:w-56" />
      <Select aria-label="Rep" value={rep} onChange={(event) => set(REP, event.target.value)} className="w-auto max-w-52">
        <option value="">All reps</option>
        {reps.map(([name, count]) => (
          <option key={name} value={name}>
            {name} ({formatNumber(count)})
          </option>
        ))}
        {repless ? <option value={NO_REP}>No rep ({formatNumber(repless)})</option> : null}
      </Select>
      {hotCount || hot ? (
        <span className="flex items-center gap-2 text-xs text-fg-muted">
          <Switch checked={hot} label="High intent only" onChange={(on) => set(HOT, on ? "1" : null)} />
          High intent only ({formatNumber(hotCount)})
        </span>
      ) : null}
      <span className="text-xs text-fg-muted tabular-nums sm:ml-auto">
        {formatNumber(visible.length)} of {formatNumber(rows.length)}
      </span>
    </Toolbar>
  );
  return { visible, bar, clear };
}
