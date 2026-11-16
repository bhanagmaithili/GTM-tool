import { Filter } from "lucide-react";

import type { FunnelStep, FunnelStepKey, MarketingSummary } from "@/shared/api/generated/model";
import { cn } from "@/shared/lib/cn";
import { formatNumber } from "@/shared/lib/format";
import { Card, CardBody, CardHeader, CountUp, Tooltip } from "@/shared/ui";
import { duration, percent } from "./format";

const HINTS: Record<FunnelStepKey, string> = {
  added: "Accounts that entered Marketing Inbound in the range",
  assigned: "They have an SDR or an AE",
  touched: "Someone called, emailed, messaged or met them since they arrived",
  demo_scheduled: "Their deal got at least as far as a scheduled demo",
  demo_done: "Their deal got at least as far as a held demo",
  closed_won: "Their deal closed won",
};

function Step({ step, added, onOpen }: { step: FunnelStep; added: number; onOpen: () => void }) {
  const share = added ? (step.count / added) * 100 : 0;
  return (
    <Tooltip content={HINTS[step.key]}>
      <button
        type="button"
        onClick={onOpen}
        disabled={!step.count}
        className="grid w-full grid-cols-[minmax(0,1fr)_3.5rem_3.5rem] items-center gap-x-3 gap-y-1 rounded-md px-2 py-1.5 text-left text-sm transition-colors duration-(--ui-duration-base) hover:bg-surface-hover hover:duration-0 focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none disabled:cursor-default disabled:hover:bg-transparent sm:grid-cols-[9rem_minmax(0,1fr)_3.5rem_3.5rem]"
      >
        <span className="truncate text-fg">{step.label}</span>
        {/* On phones the bar takes its own line under the numbers. */}
        <svg aria-hidden viewBox="0 0 100 8" preserveAspectRatio="none" className="order-last col-span-3 h-2.5 w-full sm:order-none sm:col-span-1">
          <rect width="100" height="8" rx="2" className="fill-surface-overlay" />
          <rect
            width={Math.max(share, step.count ? 1.5 : 0)}
            height="8"
            rx="2"
            className={cn("origin-left motion-grow [transform-box:fill-box]", step.key === "closed_won" ? "fill-success" : "fill-accent")}
          />
        </svg>
        <span className="text-right font-medium text-fg tabular-nums">{formatNumber(step.count)}</span>
        <span className="text-right text-fg-muted tabular-nums">{step.key === "added" ? "" : percent(step.pct_of_added)}</span>
      </button>
    </Tooltip>
  );
}

/** Every lead added in the range, followed through hand-off to a demo and a win. */
export function LeadFunnel({ summary, phrase, onOpen }: { summary: MarketingSummary; phrase: string; onOpen: (step: FunnelStep) => void }) {
  const added = summary.funnel[0]?.count ?? 0;
  const touched = summary.funnel.find((step) => step.key === "touched");
  return (
    <Card>
      <CardHeader
        className="h-auto min-h-10 flex-wrap py-1.5"
        title={
          <span className="inline-flex items-center gap-2">
            <Filter aria-hidden className="size-4 text-fg-muted" /> Leads added {phrase}
          </span>
        }
        actions={<span className="text-xs text-fg-subtle">% of MQLs added</span>}
      />
      <CardBody className="flex flex-col gap-4">
        <dl className="grid grid-cols-2 gap-x-6 gap-y-2 text-sm sm:grid-cols-4">
          <div>
            <dt className="text-xs text-fg-muted">MQL accounts</dt>
            <dd className="text-xl font-semibold tracking-tight text-fg">
              <CountUp value={added} />
            </dd>
            <dd className="text-xs text-fg-muted tabular-nums">{formatNumber(summary.mql_people)} people</dd>
          </div>
          <div>
            <dt className="text-xs text-fg-muted">Prospects added</dt>
            <dd className="text-xl font-semibold tracking-tight text-fg">
              <CountUp value={summary.prospects_added} />
            </dd>
          </div>
          <Tooltip content="Median time from a lead arriving to its first call, email, LinkedIn touch or meeting">
            <div>
              <dt className="text-xs text-fg-muted">Time to first touch</dt>
              <dd className="text-xl font-semibold tracking-tight text-fg tabular-nums">{duration(summary.hours_to_first_touch)}</dd>
            </div>
          </Tooltip>
          <div>
            <dt className="text-xs text-fg-muted">Picked up</dt>
            <dd className="text-xl font-semibold tracking-tight text-fg tabular-nums">{percent(touched?.pct_of_added)}</dd>
          </div>
        </dl>
        <div className="flex flex-col">
          {summary.funnel.map((step) => (
            <Step key={step.key} step={step} added={added} onOpen={() => onOpen(step)} />
          ))}
        </div>
      </CardBody>
    </Card>
  );
}
