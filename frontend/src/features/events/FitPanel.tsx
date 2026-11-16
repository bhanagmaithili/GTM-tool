import { useState, type ReactNode } from "react";
import { Link } from "react-router-dom";

import type { FitSummary as FitAnswer } from "@/shared/api/generated/model";
import { formatDateTime } from "@/shared/lib/format";
import { Badge, type BadgeTone } from "@/shared/ui";
import { FitSummary } from "./FitSummary";
import { humanise } from "./logistics/shared";

/** The motion codes the agent answers with, named as the rest of the CRM names them. */
export const MOTIONS: Record<string, string> = { M1: "Enterprise", M2: "Mid-market and SMB", M3: "SI partners", M4: "Support automation", M5: "Partners" };
const GRADE_TONE: Record<string, BadgeTone> = { A: "success", B: "accent", C: "neutral" };
const GRADES = ["A", "B", "C"];
const TOP = 5;
// What the panel reads by name. Every other figure the agent sent still shows, under "More figures".
const KNOWN = ["icp_accounts", "right_persona", "in_crm", "by_motion"];

type Row = Record<string, unknown>;
const isRecord = (v: unknown): v is Row => typeof v === "object" && v !== null && !Array.isArray(v);
const num = (v: unknown): number | null => (typeof v === "number" && Number.isFinite(v) ? v : null);
const text = (v: unknown): string => (typeof v === "string" ? v.trim() : "");

/** The persona answer as words: a yes/no (a JSON boolean or "true"/"false") or the persona the agent named. */
export function personaText(value: unknown): string | null {
  if (value === true || value === "true") return "Right person going";
  if (value === false || value === "false") return "Right person not confirmed";
  const named = text(value);
  return named ? `Persona: ${humanise(named)}` : null;
}

const grade = (row: Row) => text(row.fit).toUpperCase().slice(0, 1);
const hasPersona = (row: Row) => row.persona_match === true || row.persona_match === "true" || (typeof row.persona_match === "string" && !["", "false", "none"].includes(row.persona_match.toLowerCase()));

/** Best first: grade A before B before C, then those with the right person going. Unrated last. */
export function topAccounts(accounts: Row[]): Row[] {
  const rank = (row: Row) => {
    const g = GRADES.indexOf(grade(row));
    return (g < 0 ? 9 : g) * 2 + (hasPersona(row) ? 0 : 1);
  };
  return [...accounts].map((row, index) => ({ row, index })).sort((a, b) => rank(a.row) - rank(b.row) || a.index - b.index).map((x) => x.row);
}

function Tile({ label, value, hint }: { label: string; value: ReactNode; hint?: string }) {
  return (
    <div className="min-w-0 rounded-md border border-line-subtle p-3">
      <div className="text-xl font-semibold tabular-nums text-fg">{value}</div>
      <div className="mt-0.5 min-w-0 break-words text-xs text-fg-muted">{label}</div>
      {hint ? <div className="mt-0.5 min-w-0 break-words text-xs text-fg-subtle">{hint}</div> : null}
    </div>
  );
}

function Counts({ title, items }: { title: string; items: { key: string; label: string; count: number; tone?: BadgeTone }[] }) {
  return (
    <div className="min-w-0">
      <h4 className="mb-1.5 text-xs font-medium text-fg-muted">{title}</h4>
      {items.length ? (
        <ul className="flex flex-wrap gap-1.5" aria-label={title}>
          {items.map((item) => <li key={item.key} className="min-w-0"><Badge tone={item.tone ?? "neutral"}>{item.label}: {item.count.toLocaleString()}</Badge></li>)}
        </ul>
      ) : <p className="text-sm text-fg-muted">None yet.</p>}
    </div>
  );
}

function AccountRow({ row }: { row: Row }) {
  const id = text(row.company_id);
  const name = text(row.name) || "Account " + id.slice(0, 8);
  const motion = text(row.motion);
  const persona = personaText(row.persona_match);
  const reason = text(row.reason);
  return (
    <li className="flex min-w-0 flex-col gap-1 p-3">
      <div className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1">
        {grade(row) ? <Badge tone={GRADE_TONE[grade(row)] ?? "neutral"}>Fit {grade(row)}</Badge> : null}
        {id && text(row.name) ? <Link to={`/accounts/${id}`} className="min-w-0 break-words text-sm font-medium text-accent hover:underline">{name}</Link> : <span className="min-w-0 break-words text-sm font-medium text-fg">{name}</span>}
      </div>
      <p className="min-w-0 break-words text-xs text-fg-muted">{[motion ? `${motion} ${MOTIONS[motion] ?? ""}`.trim() : null, persona].filter(Boolean).join(" · ") || "No motion named"}</p>
      {reason ? <p className="min-w-0 break-words text-sm text-fg">{reason}</p> : null}
    </li>
  );
}

/** The scored event as a panel: the headline figures, accounts by fit grade and by motion, the recommendation and the best accounts. Read only. */
export function FitPanel({ fit }: { fit: FitAnswer }) {
  const [all, setAll] = useState(false);
  const summary = isRecord(fit.summary) ? fit.summary : {};
  const accounts = (fit.accounts ?? []).filter(isRecord);
  const icp = num(summary.icp_accounts), persona = num(summary.right_persona), inCrm = num(summary.in_crm);
  const byGrade = GRADES.map((g) => ({ key: g, label: `Fit ${g}`, count: accounts.filter((a) => grade(a) === g).length, tone: GRADE_TONE[g] })).filter((x) => x.count);
  const unrated = accounts.filter((a) => !GRADES.includes(grade(a))).length;
  if (unrated) byGrade.push({ key: "?", label: "Not rated", count: unrated, tone: "neutral" });
  const fromSummary = isRecord(summary.by_motion) ? Object.entries(summary.by_motion).flatMap(([k, v]) => (num(v) !== null ? [[k, v as number] as const] : [])) : [];
  const fromAccounts = Object.entries(accounts.reduce<Record<string, number>>((acc, a) => { const m = text(a.motion); if (m) acc[m] = (acc[m] ?? 0) + 1; return acc; }, {}));
  const byMotion = (fromSummary.length ? fromSummary : fromAccounts).sort(([a], [b]) => a.localeCompare(b)).map(([k, count]) => ({ key: k, label: `${k} ${MOTIONS[k] ?? ""}`.trim(), count }));
  const more = Object.fromEntries(Object.entries(summary).filter(([k]) => !KNOWN.includes(k)));
  const ranked = topAccounts(accounts);
  const shown = all ? ranked : ranked.slice(0, TOP);
  return (
    <div className="flex min-w-0 flex-col gap-4" data-testid="fit-panel">
      {fit.scored_at ? <p className="text-xs text-fg-muted">Scored {formatDateTime(fit.scored_at)}. {accounts.length.toLocaleString()} account{accounts.length === 1 ? "" : "s"} rated.</p> : null}
      {icp !== null || persona !== null || inCrm !== null ? (
        <div className="grid grid-cols-1 gap-2 min-[420px]:grid-cols-3">
          {icp !== null ? <Tile label="Accounts that match our profile" value={icp.toLocaleString()} /> : null}
          {persona !== null ? <Tile label="With the right person going" value={persona.toLocaleString()} /> : null}
          {inCrm !== null ? <Tile label="Already in the CRM" value={inCrm.toLocaleString()} /> : null}
        </div>
      ) : null}
      <div className="grid min-w-0 grid-cols-1 gap-4 md:grid-cols-2">
        <Counts title="By fit grade" items={byGrade} />
        <Counts title="By motion" items={byMotion} />
      </div>
      {fit.recommendation ? (
        <div className="min-w-0 rounded-md border border-line-subtle bg-surface-overlay p-3" data-testid="fit-recommendation">
          <h4 className="mb-1 text-xs font-medium text-fg-muted">Recommendation</h4>
          <p className="min-w-0 break-words whitespace-pre-line text-sm text-fg">{fit.recommendation}</p>
        </div>
      ) : null}
      {ranked.length ? (
        <div className="min-w-0">
          <h4 className="mb-1.5 text-xs font-medium text-fg-muted">{all ? "All rated accounts, best first" : `Top ${Math.min(TOP, ranked.length)} accounts`}</h4>
          <ul className="flex min-w-0 flex-col divide-y divide-line-subtle rounded-md border border-line-subtle" aria-label="Top accounts">
            {shown.map((row, index) => <AccountRow key={`${text(row.company_id)}-${index}`} row={row} />)}
          </ul>
          {ranked.length > TOP ? <button type="button" className="mt-1.5 text-sm text-accent hover:underline" onClick={() => setAll((v) => !v)}>{all ? "Show the top 5" : `Show all ${ranked.length.toLocaleString()}`}</button> : null}
        </div>
      ) : null}
      {Object.keys(more).length ? (
        <details className="min-w-0 text-sm" open={icp === null && persona === null && inCrm === null && !byMotion.length}>
          <summary className="cursor-pointer text-fg-muted">More figures</summary>
          <div className="mt-2"><FitSummary summary={more} /></div>
        </details>
      ) : null}
    </div>
  );
}
