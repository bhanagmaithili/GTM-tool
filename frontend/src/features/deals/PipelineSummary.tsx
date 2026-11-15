import type { ReactNode } from "react";

import type { PipelineSummary as Summary } from "@/shared/api/generated/model";
import { cn } from "@/shared/lib/cn";
import { formatNumber } from "@/shared/lib/format";
import { describeTotals } from "@/shared/lib/money";
import { PARTNER_SUMMARY_HINTS } from "@/features/partners/partnerHowWeCount";
import type { Workspace } from "@/shared/session/workspace";
import { CountUp, Skeleton, Tooltip } from "@/shared/ui";
import type { DealListState } from "./useDealListState";

const BUCKETS: Record<string, { label: string; hint: string }> = {
  active: { label: "Active", hint: "Deals in the stages counted as active" },
  inactive: { label: "Inactive", hint: "Won, lost, parked and nurture stages" },
  tofu: { label: "ToFU", hint: "Top of the funnel" },
  mofu: { label: "MoFU", hint: "Middle of the funnel" },
  bofu: { label: "BoFU", hint: "Bottom of the funnel" },
  total: { label: "Total", hint: "Every deal matching the filters" },
};

interface Toggle {
  key: "waiting_on_us" | "needs_attention" | "stalled" | "overdue_close" | "missing_close" | "committed";
  label: string;
  hint: string;
  dot: string;
  isActive: (state: DealListState) => boolean;
  apply: (state: DealListState) => Partial<DealListState>;
  clear: (state: DealListState) => Partial<DealListState>;
}

function countOf(summary: Summary, key: Toggle["key"]): number {
  return key === "waiting_on_us" ? (summary.engagement.find((row) => row.state === "waiting_on_us")?.count ?? 0) : summary[key];
}

const without = (values: string[], value: string) => values.filter((item) => item !== value);

const TOGGLES: Toggle[] = [
  {
    key: "waiting_on_us",
    label: "Waiting on us",
    hint: "Open deals where the client reached out and nobody on our side has answered",
    dot: "bg-tag-orange-fg",
    isActive: (s) => s.engagement.includes("waiting_on_us"),
    apply: (s) => ({ engagement: [...without(s.engagement, "waiting_on_us"), "waiting_on_us"] }),
    clear: (s) => ({ engagement: without(s.engagement, "waiting_on_us") }),
  },
  {
    key: "needs_attention",
    label: "Needs attention",
    hint: "Open deals with an overdue next step, or a client waiting on us",
    dot: "bg-tag-purple-fg",
    isActive: (s) => s.needs_attention,
    apply: () => ({ needs_attention: true }),
    clear: () => ({ needs_attention: false }),
  },
  {
    key: "stalled",
    label: "Over stage limit",
    hint: "Longer in their stage than the limit set for it (business days)",
    dot: "bg-tag-amber-fg",
    isActive: (s) => s.stalled,
    apply: () => ({ stalled: true }),
    clear: () => ({ stalled: false }),
  },
  {
    key: "overdue_close",
    label: "Close date passed",
    hint: "Open deals in stages that show a close date, where it's in the past",
    dot: "bg-tag-red-fg",
    isActive: (s) => s.close_passed,
    apply: () => ({ close_passed: true }),
    clear: () => ({ close_passed: false }),
  },
  {
    key: "missing_close",
    label: "No date",
    hint: "Open deals past Marketing Lead and Reprospect with no date of meeting",
    dot: "bg-tag-gray-fg",
    isActive: (s) => s.close.includes("missing"),
    apply: (s) => ({ close: [...without(s.close, "missing"), "missing"] }),
    clear: (s) => ({ close: without(s.close, "missing") }),
  },
  {
    key: "committed",
    label: "Committed",
    hint: "Open deals the AE has committed to closing",
    dot: "bg-tag-green-fg",
    isActive: (s) => s.committed,
    apply: () => ({ committed: true }),
    clear: () => ({ committed: false }),
  },
];

interface Props {
  summary: Summary | undefined;
  visibleCards: string[] | undefined;
  state: DealListState;
  update: (patch: Partial<DealListState>) => void;
  actions?: ReactNode;
  /** Partnerships explains its own figures (its stages, not the Sales ones). */
  workspace?: Workspace;
}

/** The funnel over the filtered deals (weighted by stage probability), then the hygiene counts that filter on click. */
export function PipelineSummary({ summary, visibleCards, state, update, actions, workspace = "sales" }: Props) {
  const hint = (key: string, sales: string) => (workspace === "partner" ? (PARTNER_SUMMARY_HINTS[key] ?? sales) : sales);
  const cards = summary?.buckets.filter((bucket) => !visibleCards || visibleCards.includes(bucket.key));
  return (
    <div className="flex flex-col border-b border-line">
      <div className="flex gap-2 overflow-x-auto px-4 pt-3 pb-2.5 md:px-6">
        {cards
          ? cards.map((bucket) => {
              const meta = BUCKETS[bucket.key];
              const weighted = bucket.weighted?.length ? describeTotals(bucket.weighted) : null;
              const text = hint(bucket.key, meta.hint);
              return (
                <Tooltip key={bucket.key} content={weighted ? `${text}. Weighted by stage probability: ${weighted.title}` : text}>
                  <div className="min-w-24 shrink-0 rounded-lg border border-line px-3 py-2">
                    <div className="text-xs text-fg-muted">{meta.label}</div>
                    <CountUp value={bucket.count} className="block text-lg font-semibold tracking-tight text-fg" />
                    {weighted ? <div className="text-xs text-fg-subtle tabular-nums">wtd {weighted.text}</div> : <div className="text-xs text-transparent">–</div>}
                  </div>
                </Tooltip>
              );
            })
          : Array.from({ length: 6 }, (_, index) => <Skeleton key={index} className="h-[4.25rem] w-24 shrink-0" />)}
      </div>
      <div className="flex flex-wrap items-center gap-x-1 gap-y-1.5 px-3 pb-1.5 text-sm md:px-5">
        {TOGGLES.map((toggle) => {
          const active = toggle.isActive(state);
          const value = summary ? countOf(summary, toggle.key) : undefined;
          return (
            <Tooltip key={toggle.key} content={hint(toggle.key, toggle.hint)}>
              <button
                type="button"
                aria-pressed={active}
                onClick={() => update(active ? toggle.clear(state) : toggle.apply(state))}
                className={cn(
                  "inline-flex h-6 items-center gap-1.5 rounded-md px-2 whitespace-nowrap tabular-nums motion-press focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none",
                  active ? "bg-ink text-ink-fg" : "text-fg-muted hover:bg-surface-overlay hover:text-fg",
                )}
              >
                <span aria-hidden className={cn("size-1.5 rounded-full", active ? "bg-ink-fg" : toggle.dot)} />
                {toggle.label}
                <span className={cn("font-medium", !active && "text-fg")}>{value === undefined ? "–" : formatNumber(value)}</span>
              </button>
            </Tooltip>
          );
        })}
        {actions ? <div className="ml-auto flex items-center gap-1">{actions}</div> : null}
      </div>
    </div>
  );
}
