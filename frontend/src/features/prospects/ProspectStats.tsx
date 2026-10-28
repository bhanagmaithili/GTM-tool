import type { ReactNode } from "react";

import type { ProspectSummary } from "@/shared/api/generated/model";
import { cn } from "@/shared/lib/cn";
import { formatNumber } from "@/shared/lib/format";
import { Tooltip } from "@/shared/ui";
import type { ProspectListState } from "./useProspectListState";

interface Stat {
  key: Exclude<keyof ProspectSummary, "total">;
  label: string;
  hint: string;
  dot: string;
  isActive: (state: ProspectListState) => boolean;
  apply: Partial<ProspectListState>;
  clear: Partial<ProspectListState>;
}

// The working queue first: who to call back today, who slipped, who's untouched.
const STATS: Stat[] = [
  {
    key: "followups_today",
    label: "Due today",
    hint: "Follow-ups due today, in your time zone",
    dot: "bg-tag-blue-fg",
    isActive: (s) => s.followup === "today",
    apply: { followup: "today" },
    clear: { followup: "" },
  },
  {
    key: "overdue",
    label: "Overdue",
    hint: "Follow-ups that were due before today",
    dot: "bg-tag-red-fg",
    isActive: (s) => s.followup === "overdue",
    apply: { followup: "overdue" },
    clear: { followup: "" },
  },
  {
    key: "never_called",
    label: "Never called",
    hint: "No call logged since the current SDR took them",
    dot: "bg-tag-gray-fg",
    isActive: (s) => s.calls === "never",
    apply: { calls: "never" },
    clear: { calls: "" },
  },
  {
    key: "called_3_plus",
    label: "Called 3+",
    hint: "Three or more calls: time to try another channel",
    dot: "bg-tag-amber-fg",
    isActive: (s) => s.calls === "3plus",
    apply: { calls: "3plus" },
    clear: { calls: "" },
  },
  {
    key: "meetings_booked",
    label: "Meetings",
    hint: "Their outreach reached Meeting booked",
    dot: "bg-tag-purple-fg",
    isActive: (s) => s.meetings,
    apply: { meetings: true },
    clear: { meetings: false },
  },
  {
    key: "emails_opened",
    label: "Opened email",
    hint: "Opened at least one outreach email",
    dot: "bg-tag-green-fg",
    isActive: (s) => s.opened,
    apply: { opened: true },
    clear: { opened: false },
  },
  {
    key: "missing_email",
    label: "No email",
    hint: "No email address yet. Select them and choose Enrich.",
    dot: "bg-tag-orange-fg",
    isActive: (s) => s.email.length === 1 && s.email[0] === "missing_email",
    apply: { email: ["missing_email"] },
    clear: { email: [] },
  },
];

interface Props {
  summary: ProspectSummary | undefined;
  state: ProspectListState;
  update: (patch: Partial<ProspectListState>) => void;
  /** Controls at the right end of the line: sort and columns. */
  actions?: ReactNode;
}

/** Counts over the whole filtered list (not just this page); each one filters to itself on click. The total is in the page header. */
export function ProspectStats({ summary, state, update, actions }: Props) {
  return (
    <div className="flex flex-wrap items-center gap-x-1 gap-y-1.5 border-b border-line px-3 py-1.5 text-sm md:px-5">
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
                "inline-flex h-6 items-center gap-1.5 rounded-md px-2 whitespace-nowrap tabular-nums motion-press focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none",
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
      {actions ? <div className="ml-auto flex items-center gap-1">{actions}</div> : null}
    </div>
  );
}
