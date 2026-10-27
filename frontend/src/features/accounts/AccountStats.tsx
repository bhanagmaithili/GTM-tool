import type { ReactNode } from "react";

import type { AccountSummary } from "@/shared/api/generated/model";
import { cn } from "@/shared/lib/cn";
import { formatNumber } from "@/shared/lib/format";
import { Skeleton, Tooltip } from "@/shared/ui";
import type { AccountListState } from "./useAccountListState";

interface Stat {
  key: keyof AccountSummary;
  label: string;
  hint: string;
  dot: string;
  isActive: (state: AccountListState) => boolean;
  apply: Partial<AccountListState>;
  clear: Partial<AccountListState>;
}

const STATS: Stat[] = [
  {
    key: "hot",
    label: "Hot",
    hint: "ICP fit score 75 or more",
    dot: "bg-tag-orange-fg",
    isActive: (s) => s.tier.length === 1 && s.tier[0] === "hot",
    apply: { tier: ["hot"] },
    clear: { tier: [] },
  },
  {
    key: "warm",
    label: "Warm",
    hint: "ICP fit score 50 to 74",
    dot: "bg-tag-amber-fg",
    isActive: (s) => s.tier.length === 1 && s.tier[0] === "warm",
    apply: { tier: ["warm"] },
    clear: { tier: [] },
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
    key: "unenriched",
    label: "Not enriched",
    hint: "Never enriched from a data provider. Select them and choose Enrich.",
    dot: "bg-tag-gray-fg",
    isActive: (s) => s.enriched === "false",
    apply: { enriched: "false" },
    clear: { enriched: "" },
  },
];

interface Props {
  summary: AccountSummary | undefined;
  state: AccountListState;
  update: (patch: Partial<AccountListState>) => void;
  /** Controls at the right end of the line, e.g. sort. */
  actions?: ReactNode;
}

/** Counts over the whole filtered list (not just this page); each one filters to itself on click. */
export function AccountStats({ summary, state, update, actions }: Props) {
  return (
    <div className="flex flex-wrap items-center gap-x-1 gap-y-1.5 border-b border-line px-4 py-1.5 text-sm md:px-6">
      <span className="mr-2 text-fg-muted tabular-nums">
        {summary ? (
          <>
            <span className="font-medium text-fg">{formatNumber(summary.total)}</span> accounts ·{" "}
            <span className="font-medium text-fg">{formatNumber(summary.prospects)}</span> prospects
          </>
        ) : (
          <Skeleton className="inline-block h-4 w-40 align-middle" />
        )}
      </span>
      {STATS.map((stat) => {
        const active = stat.isActive(state);
        const value = summary?.[stat.key];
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
  );
}
