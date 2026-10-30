import { keepPreviousData } from "@tanstack/react-query";
import { ChevronDown, ChevronLeft, ChevronRight } from "lucide-react";
import { Fragment, useState } from "react";
import { Link } from "react-router-dom";

import { useGetAttainment } from "@/shared/api/generated/plan/plan";
import type { AttainmentDeal, AttainmentRow } from "@/shared/api/generated/model";
import { cn } from "@/shared/lib/cn";
import { formatDay } from "@/shared/lib/format";
import { Button, EmptyState, ErrorState, Skeleton } from "@/shared/ui";
import { compactMoney } from "./charts/delta";
import { StatTile } from "./charts/StatTile";
import type { TabProps } from "./tabProps";

const pct = (value: number | null | undefined) => (value === null || value === undefined ? "—" : `${Math.round(value)}%`);
// Attainment: a quarter at quota is the line; coverage: the full pipeline goal (3x quota) is the line.
const attainmentTone = (value: number | null | undefined) => (value === null || value === undefined ? "default" : value >= 100 ? "good" : value < 40 ? "bad" : "default");
const coverageTone = (value: number | null | undefined) => (value === null || value === undefined ? "default" : value >= 100 ? "good" : value < 66 ? "bad" : "warn");
const BAR = { good: "bg-success", warn: "bg-warning", bad: "bg-danger", default: "bg-accent" } as const;
// Bar widths as classes (no inline styles): 0%, 10% … 100%.
const WIDTHS = ["w-0", "w-[10%]", "w-[20%]", "w-[30%]", "w-[40%]", "w-1/2", "w-[60%]", "w-[70%]", "w-[80%]", "w-[90%]", "w-full"];

function Meter({ value, tone }: { value: number | null | undefined; tone: keyof typeof BAR }) {
  if (value === null || value === undefined) return <span className="text-fg-subtle">—</span>;
  return (
    <div className="flex items-center gap-2">
      <div className="h-1.5 w-20 overflow-hidden rounded-full bg-surface-overlay" aria-hidden>
        <div className={cn("h-full rounded-full", BAR[tone], WIDTHS[Math.round(Math.min(1, value / 100) * 10)])} />
      </div>
      <span className="text-sm text-fg tabular-nums">{pct(value)}</span>
    </div>
  );
}

function Deals({ title, deals, empty }: { title: string; deals: AttainmentDeal[]; empty: string }) {
  return (
    <div className="min-w-0 flex-1">
      <h4 className="mb-1 text-xs font-semibold tracking-wide text-fg-muted uppercase">{title}</h4>
      {deals.length ? (
        <ul className="flex flex-col gap-0.5 text-sm">
          {deals.map((deal) => (
            <li key={deal.id} className="flex items-baseline gap-2">
              <Link to={`/deals/${deal.id}`} className="min-w-0 truncate text-fg hover:underline">
                {deal.name}
              </Link>
              <span className="truncate text-xs text-fg-muted">{[deal.stage, deal.on ? formatDay(deal.on) : null].filter(Boolean).join(" · ")}</span>
              <span className="ml-auto text-fg tabular-nums">{compactMoney(deal.amount)}</span>
            </li>
          ))}
        </ul>
      ) : (
        <p className="text-sm text-fg-muted">{empty}</p>
      )}
    </div>
  );
}

function Row({ row, past, open, onToggle }: { row: AttainmentRow; past: boolean; open: boolean; onToggle: () => void }) {
  return (
    <Fragment>
      <tr className="border-t border-line">
        <td className="py-2 pr-3">
          <button type="button" aria-expanded={open} onClick={onToggle} className="inline-flex items-center gap-1 text-left font-medium text-fg hover:underline">
            <ChevronDown className={cn("size-3.5 text-fg-subtle transition-transform", !open && "-rotate-90")} />
            {row.person.name}
          </button>
          {row.ramp ? <div className="pl-5 text-xs text-fg-muted">{row.ramp}</div> : null}
        </td>
        <td className="py-2 pr-3 text-right tabular-nums">{compactMoney(row.quota)}</td>
        <td className="py-2 pr-3 text-right tabular-nums">{compactMoney(row.closed)}</td>
        <td className="py-2 pr-3">
          <Meter value={row.attainment} tone={attainmentTone(row.attainment)} />
        </td>
        {past ? null : (
          <>
            <td className="py-2 pr-3 text-right tabular-nums">{compactMoney(row.pipeline ?? 0)}</td>
            <td className="py-2 pr-3 text-right text-fg-muted tabular-nums">{compactMoney(row.pipeline_goal)}</td>
            <td className="py-2">
              <Meter value={row.coverage} tone={coverageTone(row.coverage)} />
            </td>
          </>
        )}
      </tr>
      {open ? (
        <tr>
          <td colSpan={past ? 4 : 7} className="pb-3 pl-5">
            <div className="flex flex-col gap-4 rounded-lg bg-surface-raised p-3 md:flex-row">
              <Deals title="Closed this quarter" deals={row.won} empty="Nothing closed yet." />
              {past ? null : <Deals title="Qualified pipeline" deals={row.open} empty="No open qualified deals." />}
            </div>
          </td>
        </tr>
      ) : null}
    </Fragment>
  );
}

/** The quarter against quota: what each AE has closed, and whether their qualified pipeline covers the goal. */
export function AttainmentTab({ scope }: TabProps) {
  const [offset, setOffset] = useState(0);
  const [opened, setOpened] = useState<Set<string>>(new Set());
  const query = useGetAttainment({ offset, ...(scope.reps.length ? { reps: scope.reps } : {}) }, { query: { placeholderData: keepPreviousData } });
  const a = query.data;
  if (query.isLoading) return <Skeleton className="h-96" />;
  if (query.error || !a) return <ErrorState title="Couldn't load attainment" />;
  const multiple = `${a.coverage_multiple}×`;
  const toggle = (id: string) =>
    setOpened((current) => {
      const next = new Set(current);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });

  return (
    <div className={cn("flex flex-col gap-5 transition-opacity", query.isPlaceholderData && "opacity-60")}>
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
        <div className="inline-flex items-center gap-1">
          <Button size="icon-sm" variant="ghost" aria-label="Previous quarter" disabled={offset <= -8} onClick={() => setOffset(offset - 1)}>
            <ChevronLeft />
          </Button>
          <span className="min-w-28 text-center text-sm font-medium text-fg">{a.quarter_label}</span>
          <Button size="icon-sm" variant="ghost" aria-label="Next quarter" disabled={offset >= 4} onClick={() => setOffset(offset + 1)}>
            <ChevronRight />
          </Button>
          {offset ? (
            <Button size="sm" variant="ghost" onClick={() => setOffset(0)}>
              This quarter
            </Button>
          ) : null}
        </div>
        <span className="text-xs text-fg-muted">
          {formatDay(a.starts)} to {formatDay(a.ends)} · first-year ACV in USD, as the sales plan counts it · the AE filter applies, the dates above don't
        </span>
      </div>
      <section aria-label="Attainment" className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <StatTile label="Quota" value={compactMoney(a.quota)} hint="The quarter's quota for every AE shown, ramp included." detail={`${a.rows.length} AEs`} />
        <StatTile
          label="Quota attainment"
          value={pct(a.attainment)}
          tone={attainmentTone(a.attainment)}
          hint="First-year ACV won this quarter as a share of quota. Deals the CEO closed himself don't count."
          detail={`${compactMoney(a.closed)} closed`}
        />
        <StatTile
          label="Pipeline coverage"
          value={a.past ? "—" : pct(a.coverage)}
          tone={a.past ? "default" : coverageTone(a.coverage)}
          hint={`Open qualified pipeline as a share of the pipeline goal (${multiple} quota). Stages: ${a.qualified_stages.join(", ")}.`}
          detail={a.past ? "Pipeline is today's, so a past quarter shows attainment only" : `${compactMoney(a.pipeline ?? 0)} of ${compactMoney(a.pipeline_goal)}`}
        />
        <StatTile label="Pipeline goal" value={compactMoney(a.pipeline_goal)} hint={`${multiple} the quarter's quota, set in Settings → Sales plan.`} detail={`${multiple} quota`} />
      </section>
      {a.rows.length ? (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[40rem] text-sm">
            <thead>
              <tr className="text-left text-xs text-fg-muted">
                <th className="py-2 pr-3 font-medium">AE</th>
                <th className="py-2 pr-3 text-right font-medium">Quota</th>
                <th className="py-2 pr-3 text-right font-medium">Closed</th>
                <th className="py-2 pr-3 font-medium">Attainment</th>
                {a.past ? null : (
                  <>
                    <th className="py-2 pr-3 text-right font-medium">Qualified pipeline</th>
                    <th className="py-2 pr-3 text-right font-medium">Goal ({multiple})</th>
                    <th className="py-2 font-medium">Coverage</th>
                  </>
                )}
              </tr>
            </thead>
            <tbody>
              {a.rows.map((row) => (
                <Row key={row.person.id} row={row} past={a.past} open={opened.has(row.person.id)} onToggle={() => toggle(row.person.id)} />
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <EmptyState title="No AEs on the sales plan" description="Add AEs in Settings → Sales plan to see their quota and attainment." />
      )}
    </div>
  );
}
