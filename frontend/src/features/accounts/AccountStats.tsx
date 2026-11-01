import { ChevronRight } from "lucide-react";
import type { ReactNode } from "react";

import type { AccountSummary } from "@/shared/api/generated/model";
import { cn } from "@/shared/lib/cn";
import { formatNumber } from "@/shared/lib/format";
import { Skeleton, Tooltip } from "@/shared/ui";
import type { AccountListState } from "./useAccountListState";

type Count = Exclude<keyof AccountSummary, "journey">;

interface Stat {
  key: Count;
  label: string;
  hint: string;
  dot: string;
  isActive: (state: AccountListState) => boolean;
  apply: Partial<AccountListState>;
  clear: Partial<AccountListState>;
  /** Data-quality counts only show up when there's something to fix. */
  hideWhenZero?: boolean;
}

const STATS: Stat[] = [
  {
    key: "tier_a",
    label: "Tier A",
    hint: "Sourcing 1 put them in tier A: strong fit and intent",
    dot: "bg-tag-green-fg",
    isActive: (s) => s.fit.join() === "A",
    apply: { fit: ["A"] },
    clear: { fit: [] },
  },
  {
    key: "tier_b",
    label: "Tier B",
    hint: "Sourcing 1 put them in tier B",
    dot: "bg-tag-blue-fg",
    isActive: (s) => s.fit.join() === "B",
    apply: { fit: ["B"] },
    clear: { fit: [] },
  },
  {
    key: "intent_high",
    label: "High intent",
    hint: "Intent 1's latest score is 6 or more",
    dot: "bg-tag-red-fg",
    isActive: (s) => s.agent_intent.join() === "high",
    apply: { agent_intent: ["high"] },
    clear: { agent_intent: [] },
  },
  {
    key: "intent_hot",
    label: "Recotap hot",
    hint: "Recotap sees them researching the problem now (ads, website, G2, Bombora). It's one input to Intent 1.",
    dot: "bg-tag-orange-fg",
    isActive: (s) => s.intent.join() === "hot",
    apply: { intent: ["hot"] },
    clear: { intent: [] },
    hideWhenZero: true,
  },
  {
    key: "engaged",
    label: "Engaged",
    hint: "Disposition Working or Interested",
    dot: "bg-tag-green-fg",
    isActive: (s) => s.disposition.join() === "working,interested",
    apply: { disposition: ["working", "interested"] },
    clear: { disposition: [] },
  },
  {
    key: "never_touched",
    label: "Never touched",
    hint: "Nobody has called, emailed or messaged anyone there yet",
    dot: "bg-tag-blue-fg",
    isActive: (s) => s.touched === "never",
    apply: { touched: "never" },
    clear: { touched: "" },
  },
  {
    key: "unresolved_domains",
    label: "No real domain",
    hint: "Still on a placeholder domain: add the real website so prospect matching works",
    dot: "bg-tag-red-fg",
    isActive: (s) => s.unresolved === "true",
    apply: { unresolved: "true" },
    clear: { unresolved: "" },
    hideWhenZero: true,
  },
];

interface Props {
  summary: AccountSummary | undefined;
  state: AccountListState;
  update: (patch: Partial<AccountListState>) => void;
  /** Controls at the right end of the line, e.g. sort. */
  actions?: ReactNode;
}

/** Recotap's journey stages over the filtered list, an input to Intent 1; shown once Recotap has staged any of them. */
function JourneyStrip({ summary, state, update }: Omit<Props, "actions">) {
  const stages = summary?.journey ?? [];
  if (!stages.some((stage) => stage.count)) return null;
  return (
    <div className="flex flex-wrap items-center gap-x-1 gap-y-1.5 border-b border-line px-4 py-1.5 text-sm md:px-6">
      <Tooltip content="Where each account is in its buying journey: a live deal's stage, or Recotap's read of their intent">
        <span className="mr-2 text-fg-muted">Recotap journey</span>
      </Tooltip>
      {stages.map(({ stage, count }, index) => {
        const active = state.journey.length === 1 && state.journey[0] === stage;
        return (
          <button
            key={stage}
            type="button"
            aria-pressed={active}
            onClick={() => update({ journey: active ? [] : [stage] })}
            className={cn(
              "inline-flex h-6 items-center gap-1.5 rounded-md px-2 tabular-nums transition-colors",
              active ? "bg-ink text-ink-fg" : "text-fg-muted hover:bg-surface-overlay hover:text-fg",
            )}
          >
            {index ? <ChevronRight aria-hidden className="-ml-1 size-3 text-fg-subtle" /> : null}
            {stage}
            <span className={cn("font-medium", !active && "text-fg")}>{formatNumber(count)}</span>
          </button>
        );
      })}
    </div>
  );
}

/** Counts over the whole filtered list (not just this page); each one filters to itself on click. */
export function AccountStats({ summary, state, update, actions }: Props) {
  return (
    <>
      <div className="flex flex-wrap items-center gap-x-1 gap-y-1.5 border-b border-line px-4 py-1.5 text-sm md:px-6">
        <span className="mr-2 text-fg-muted tabular-nums">
          {summary ? (
            <>
              <span className="font-medium text-fg">{formatNumber(summary.total)}</span> accounts · <span className="font-medium text-fg">{formatNumber(summary.prospects)}</span>{" "}
              prospects
            </>
          ) : (
            <Skeleton className="inline-block h-4 w-40 align-middle" />
          )}
        </span>
        {STATS.map((stat) => {
          const active = stat.isActive(state);
          const value = summary?.[stat.key];
          if (stat.hideWhenZero && !active && !value) return null;
          return (
            <Tooltip key={stat.key} content={stat.hint}>
              <button
                type="button"
                aria-pressed={active}
                onClick={() => update(active ? stat.clear : stat.apply)}
                className={cn(
                  "inline-flex h-6 items-center gap-1.5 rounded-md px-2 tabular-nums transition-colors",
                  active ? "bg-ink text-ink-fg" : "text-fg-muted hover:bg-surface-overlay hover:text-fg",
                )}
              >
                <span aria-hidden className={cn("size-1.5 rounded-full", active ? "bg-ink-fg" : stat.dot)} />
                {stat.label}
                <span className={cn("font-medium", !active && "text-fg")}>{value === undefined ? "–" : formatNumber(value)}</span>
              </button>
            </Tooltip>
          );
        })}
        {actions ? <div className="ml-auto">{actions}</div> : null}
      </div>
      <JourneyStrip summary={summary} state={state} update={update} />
    </>
  );
}
