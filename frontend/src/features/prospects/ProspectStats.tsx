import type { ReactNode } from "react";

import type { ProspectSummary } from "@/shared/api/generated/model";
import { cn } from "@/shared/lib/cn";
import { formatNumber } from "@/shared/lib/format";
import { Skeleton, Tooltip } from "@/shared/ui";
import type { ProspectListState } from "./useProspectListState";

interface Stat {
  key: Exclude<keyof ProspectSummary, "total" | "emails_opened">;
  label: string;
  hint: string;
  danger?: boolean;
  isActive: (state: ProspectListState) => boolean;
  apply: Partial<ProspectListState>;
  clear: Partial<ProspectListState>;
}

// The working queue first: who's due, who slipped, who's untouched, then where the rest stand.
const STATS: Stat[] = [
  { key: "followups_today", label: "due today", hint: "Follow-ups due today, in your time zone", isActive: (s) => s.followup === "today", apply: { followup: "today" }, clear: { followup: "" } },
  { key: "overdue", label: "overdue", danger: true, hint: "Follow-ups that were due before today", isActive: (s) => s.followup === "overdue", apply: { followup: "overdue" }, clear: { followup: "" } },
  { key: "never_called", label: "never called", hint: "No call logged since the current SDR took them", isActive: (s) => s.calls === "never", apply: { calls: "never" }, clear: { calls: "" } },
  { key: "called_3_plus", label: "called 3+", hint: "Three or more calls: time to try another channel", isActive: (s) => s.calls === "3plus", apply: { calls: "3plus" }, clear: { calls: "" } },
  { key: "in_campaign", label: "in campaign", hint: "In a sequence right now", isActive: (s) => s.campaign === "in", apply: { campaign: "in" }, clear: { campaign: "" } },
  { key: "waiting_review", label: "waiting for review", hint: "No campaign drafts until someone approves them", isActive: (s) => s.prospect_status.join() === "pending_review", apply: { prospect_status: ["pending_review"] }, clear: { prospect_status: [] } },
  { key: "meetings_booked", label: "meetings", hint: "A meeting is booked with them", isActive: (s) => s.meetings, apply: { meetings: true }, clear: { meetings: false } },
  { key: "missing_email", label: "no email", hint: "No email address yet", isActive: (s) => s.email.join() === "missing_email", apply: { email: ["missing_email"] }, clear: { email: [] } },
];

interface Props {
  summary: ProspectSummary | undefined;
  state: ProspectListState;
  update: (patch: Partial<ProspectListState>) => void;
  /** Controls at the right end of the line: columns and sort. */
  actions?: ReactNode;
}

/** One quiet line of counts over the whole filtered list. A count shows when it has something to say, and filters to itself on click. */
export function ProspectStats({ summary, state, update, actions }: Props) {
  return (
    <div data-tour="prospects-count-line" className="flex flex-wrap items-center gap-x-1 gap-y-1 border-b border-line px-4 py-1.5 text-sm md:px-6">
      {summary ? (
        <span className="mr-1 text-fg-muted tabular-nums">
          <span className="font-medium text-fg">{formatNumber(summary.total)}</span> people
        </span>
      ) : (
        <Skeleton className="inline-block h-4 w-24 align-middle" />
      )}
      {STATS.map((stat) => {
        const active = stat.isActive(state);
        const value = summary?.[stat.key];
        if (!value && !(active && summary)) return null;
        return (
          <Tooltip key={stat.key} content={stat.hint}>
            <button
              type="button"
              aria-pressed={active}
              onClick={() => update(active ? stat.clear : stat.apply)}
              className={cn("inline-flex h-6 items-center gap-1 rounded-md px-1.5 whitespace-nowrap tabular-nums transition-colors", active ? "bg-ink text-ink-fg" : "text-fg-muted hover:bg-surface-overlay hover:text-fg")}
            >
              <span aria-hidden>·</span>
              <span className={cn("font-medium", !active && (stat.danger ? "text-danger" : "text-fg"))}>{value === undefined ? "–" : formatNumber(value)}</span> {stat.label}
            </button>
          </Tooltip>
        );
      })}
      {actions ? <div className="ml-auto">{actions}</div> : null}
    </div>
  );
}
