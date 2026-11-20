import { useState, type ReactNode } from "react";

import { TierSegmentFilter, type TierSegment } from "@/features/accounts/TierSegmentFilter";

import type { SequenceDetail, StepResult } from "@/shared/api/generated/model";
import { useGetSequenceResults } from "@/shared/api/generated/sequences/sequences";
import { cn } from "@/shared/lib/cn";
import { formatNumber } from "@/shared/lib/format";
import { Button, ErrorState, Skeleton } from "@/shared/ui";
import { KIND_ICON, KIND_TINT } from "./stepCopy";
import { StepPeopleSheet, type StepPick } from "./StepPeopleSheet";
import { STATE_WORDS } from "./stepStates";

const rate = (part: number, whole: number) => (whole ? `${Math.round((part / whole) * 100)}%` : "—");

function Stat({ label, value, sub }: { label: string; value: number; sub?: ReactNode }) {
  return (
    <div className="rounded-lg border border-line px-3 py-2.5">
      <div className="text-xs text-fg-muted">{label}</div>
      <div className="text-lg font-semibold text-fg tabular-nums">{formatNumber(value)}</div>
      {sub ? <div className="truncate text-xs text-fg-subtle">{sub}</div> : null}
    </div>
  );
}

function Variants({ step }: { step: StepResult }) {
  const entries = Object.entries(step.variants ?? {});
  if (entries.length < 2) return null;
  return (
    <div className="mt-1.5 flex flex-wrap gap-x-4 gap-y-1 text-xs text-fg-muted">
      {entries.map(([name, numbers]) => (
        <span key={name}>
          Version {name}: {formatNumber(numbers.sent ?? 0)} sent, {formatNumber(numbers.replies ?? 0)} replies ({rate(numbers.replies ?? 0, numbers.sent ?? 0)})
        </span>
      ))}
    </div>
  );
}

const NUMBERS = [
  { key: "reached", label: "Reached" },
  { key: "done", label: "Done" },
  { key: "waiting", label: "Waiting" },
  { key: "skipped", label: "Skipped" },
  { key: "replies", label: "Replies" },
  { key: "meetings", label: "Meetings" },
  { key: "bounced", label: "Bounced" },
  { key: "to_come", label: "To come" },
] as const;

/** How the sequence is doing: replies, meetings and bounces overall, then step by step (and version A against B). */
export function ResultsTab({ detail }: { detail: SequenceDetail }) {
  const [narrow, setNarrow] = useState<TierSegment>({ abm_tier: [], segment: [] });
  // The names behind a number of a step (20 Nov 2026): pressed from the table, read with the same narrowing, so the list's total is that number.
  const [pick, setPick] = useState<StepPick | null>(null);
  const results = useGetSequenceResults(detail.id, { ...(narrow.abm_tier.length ? { abm_tier: narrow.abm_tier as never } : {}), ...(narrow.segment.length ? { segment: narrow.segment as never } : {}) }, { query: { placeholderData: (previous) => previous } });
  if (results.isLoading) return <Skeleton className="m-4 h-64 md:m-6" />;
  if (results.error || !results.data) {
    return <ErrorState title="Results didn't load" action={<Button onClick={() => void results.refetch()}>Try again</Button>} />;
  }
  const r = results.data;
  return (
    <div className="flex flex-col gap-6 px-4 py-5 md:px-6">
      <div className="flex flex-wrap items-center gap-2">
        <TierSegmentFilter value={narrow} onChange={setNarrow} />
        {narrow.abm_tier.length || narrow.segment.length ? <span className="text-xs text-fg-muted">Showing only people at the accounts you picked.</span> : null}
      </div>
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 xl:grid-cols-6">
        <Stat label="People added" value={r.enrolled} sub={`${formatNumber(r.people.active ?? 0)} in progress`} />
        <Stat label="Replied" value={r.replied} sub={`${rate(r.replied, r.enrolled)} of people added`} />
        <Stat label="Positive replies" value={r.positive} sub="As tagged by the rep" />
        <Stat label="Meetings booked" value={r.meetings} sub={rate(r.meetings, r.enrolled)} />
        <Stat label="Bounced" value={r.bounced} sub={rate(r.bounced, r.enrolled)} />
        <Stat label="Opted out" value={r.opted_out} />
      </div>
      <p className="text-sm text-fg-muted">
        Touches: <span className="text-fg tabular-nums">{formatNumber(r.automatic_touches)}</span> sent automatically and{" "}
        <span className="text-fg tabular-nums">{formatNumber(r.manual_touches)}</span> done by hand. Both count toward the activity targets, shown apart.
      </p>
      <section className="flex flex-col gap-2">
        <h2 className="text-sm font-semibold text-fg">Step by step</h2>
        <div className="overflow-x-auto rounded-lg border border-line">
          <table className="w-full min-w-[48rem] text-sm">
            <thead>
              <tr className="border-b border-line bg-surface-raised text-left text-xs text-fg-muted">
                <th className="px-3 py-2 font-medium">Step</th>
                {NUMBERS.map((number) => (
                  <th key={number.key} className="px-3 py-2 text-right font-medium">
                    {number.label}
                  </th>
                ))}
                <th className="px-3 py-2 text-right font-medium">Reply rate</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line-subtle">
              {r.steps.length ? (
                r.steps.map((step) => {
                  const Icon = KIND_ICON[step.kind];
                  return (
                    <tr key={step.number} className="align-top">
                      <td className="px-3 py-2.5">
                        <span className="flex items-start gap-2">
                          <span aria-hidden className={cn("mt-0.5 grid size-5 shrink-0 place-items-center rounded [&_svg]:size-3", KIND_TINT[step.kind])}>
                            {Icon ? <Icon /> : null}
                          </span>
                          <span className="min-w-0">
                            <span className="text-fg">
                              {step.number}. {step.summary}
                            </span>
                            <Variants step={step} />
                          </span>
                        </span>
                      </td>
                      {NUMBERS.map((number) => {
                        const count = step[number.key] ?? 0;
                        return (
                          <td key={number.key} className="px-3 py-2.5 text-right text-fg tabular-nums">
                            {count ? (
                              <button
                                type="button"
                                className="font-medium text-accent tabular-nums hover:underline"
                                aria-label={`Step ${step.number}: ${formatNumber(count)} ${STATE_WORDS[number.key]}. See who.`}
                                onClick={() => setPick({ number: step.number, summary: step.summary, state: number.key, count })}
                              >
                                {formatNumber(count)}
                              </button>
                            ) : (
                              <span className="text-fg-subtle">0</span>
                            )}
                          </td>
                        );
                      })}
                      <td className="px-3 py-2.5 text-right text-fg-muted tabular-nums">{rate(step.replies, step.done)}</td>
                    </tr>
                  );
                })
              ) : (
                <tr>
                  <td colSpan={NUMBERS.length + 2} className="px-3 py-6 text-center text-fg-muted">
                    Nothing yet: results show once people are in it.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
        <p className="text-xs text-fg-subtle">
          Press a number to see who. To come: still in the campaign and not at that step yet. Reply rate: replies after the step, out of those done at it.
        </p>
        <p className="text-xs text-fg-subtle">Opens aren&apos;t counted: Apple Mail opens every email for its users, so open rates mislead.</p>
      </section>
      {pick ? (
        <StepPeopleSheet
          sequenceId={detail.id}
          pick={pick}
          narrow={{ ...(narrow.abm_tier.length ? { abm_tier: narrow.abm_tier as never } : {}), ...(narrow.segment.length ? { segment: narrow.segment as never } : {}) }}
          onClose={() => setPick(null)}
        />
      ) : null}
    </div>
  );
}
