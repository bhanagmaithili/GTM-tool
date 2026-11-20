import { Fragment } from "react";
import { Link } from "react-router-dom";

import type { JourneyStep } from "@/shared/api/generated/model";
import { cn } from "@/shared/lib/cn";
import { formatNumber } from "@/shared/lib/format";
import { Tooltip } from "@/shared/ui";
import { SMALL_BASE } from "../charts/delta";
import type { AnalyticsScope } from "../useAnalyticsScope";
import { drillLink } from "./drillFilter";
import { TrustTag } from "./TrustTag";

// Only outreach and deals follow one another closely enough for a rate to say something.
const RATED = new Set(["responded", "meeting", "demo_done", "qualified", "poc", "commercial", "won"]);
const COLUMNS = "lg:grid-cols-[11rem_minmax(6rem,1fr)_6rem_5rem_minmax(14rem,1.2fr)_5.5rem]";
const COLUMNS_NO_NOW = "lg:grid-cols-[11rem_minmax(6rem,1fr)_6rem_5rem_5.5rem]";

function rate(step: JourneyStep, above: JourneyStep | undefined) {
  if (!RATED.has(step.key) || !above?.count) return null;
  const pct = Math.round((step.count / above.count) * 100);
  return pct > 100 ? null : { pct, small: above.count < SMALL_BASE, of: above.label.toLowerCase(), base: above.count };
}

/** Sourcing to won as one list: how many accounts passed each step in the period, and what's sitting there now. */
export function FunnelRows({ steps, showNow = true, scope }: { steps: JourneyStep[]; showNow?: boolean; scope?: Pick<AnalyticsScope, "windowDays" | "from" | "to"> }) {
  const max = Math.max(...steps.map((step) => step.count), 1);
  let group = "";
  return (
    <div role="table" aria-label="Sourcing to won" className="flex flex-col">
      <div role="row" className={cn("hidden gap-x-3 border-b border-line-subtle px-4 py-1.5 text-xs text-fg-muted lg:grid", showNow ? COLUMNS : COLUMNS_NO_NOW)}>
        <span role="columnheader">Step</span>
        <span role="columnheader">Accounts in the period</span>
        <span role="columnheader" aria-label="Count" />
        <span role="columnheader" className="text-right">
          Of step above
        </span>
        {showNow ? <span role="columnheader">Sitting here now</span> : null}
        <span role="columnheader" className="text-right">
          Data
        </span>
      </div>
      {steps.map((step, index) => {
        const newGroup = step.group !== group;
        group = step.group;
        const change = rate(step, steps[index - 1]);
        const width = (step.count / max) * 100;
        return (
          <Fragment key={step.key}>
            {newGroup ? <p className="px-4 pt-3 pb-1 text-xs font-medium text-fg-muted">{step.group}</p> : null}
            <div role="row" className={cn("grid grid-cols-[minmax(0,1fr)_6rem_auto] items-center gap-x-3 gap-y-1 px-4 py-1.5 text-sm", showNow ? COLUMNS : COLUMNS_NO_NOW)}>
              <span className="min-w-0 truncate">
                {step.to ? (
                  <Tooltip content={step.trust_note}>
                    <Link to={step.to} className="text-fg hover:underline">
                      {step.label}
                    </Link>
                  </Tooltip>
                ) : (
                  <Tooltip content={step.trust_note}>
                    <span className="cursor-help text-fg">{step.label}</span>
                  </Tooltip>
                )}
              </span>
              <svg aria-hidden viewBox="0 0 100 8" preserveAspectRatio="none" className="order-last col-span-3 h-2 w-full lg:order-none lg:col-span-1">
                <rect width="100" height="8" rx="2" className="fill-surface-overlay" />
                <rect width={Math.max(width, step.count ? 1 : 0)} height="8" rx="2" className="fill-accent" />
              </svg>
              <span className="text-right font-medium text-fg tabular-nums">
                {(() => {
                  const to = scope ? drillLink(`team_${step.key}`, scope, step.count) : undefined;
                  return to ? <Link to={to} className="underline" aria-label={`${step.label}: ${formatNumber(step.count)} accounts, open the list`}>{formatNumber(step.count)}</Link> : formatNumber(step.count);
                })()}
                {scope ? <span className="ml-1 text-xs font-normal text-fg-muted">{step.count === 1 ? "account" : "accounts"}</span> : null}
              </span>
              <span className="hidden text-right text-xs text-fg-muted tabular-nums lg:block">
                {change ? (
                  <Tooltip content={`${formatNumber(step.count)} of ${formatNumber(change.base)} ${change.of}. Accounts moving through in the same period, not one group followed over time.`}>
                    <span className={cn("cursor-help", change.small && "text-fg-subtle")}>{change.pct}%</span>
                  </Tooltip>
                ) : null}
              </span>
              {showNow ? <span className="order-last col-span-3 min-w-0 text-xs text-fg-muted lg:order-none lg:col-span-1 lg:truncate">{step.now}</span> : null}
              <span className="justify-self-end">
                <TrustTag trust={step.trust} note={step.trust_note} />
              </span>
            </div>
          </Fragment>
        );
      })}
    </div>
  );
}
