import type { ReadinessView } from "@/shared/api/generated/model";

/** Words for the section header: "3 gaps", or "Ready". */
export function readinessCount(readiness: ReadinessView): string {
  return readiness.ready ? "Ready" : `${(readiness.gaps ?? []).length} ${(readiness.gaps ?? []).length === 1 ? "gap" : "gaps"}`;
}

/** The latest daily readiness report of an event in its last three weeks: what is still missing. Read only; the section around it carries the title. */
export function ReadinessPanel({ readiness }: { readiness: ReadinessView }) {
  return (
    <div data-tour="event-readiness" className="flex min-w-0 flex-col gap-2">
      <p className="text-xs text-fg-muted">As of {readiness.day}, {readiness.days_to_go >= 0 ? `${readiness.days_to_go} days to go` : "under way"}. Checked every morning.</p>
      {readiness.ready ? (
        <p className="text-sm">Nothing is missing today.</p>
      ) : (
        <ul className="flex min-w-0 flex-col divide-y divide-line-subtle rounded-md border border-line-subtle">
          {(readiness.gaps ?? []).map((gap) => (
            <li key={gap.key} className="min-w-0 px-3 py-2"><p className="break-words text-sm font-medium">{gap.label}</p><p className="break-words text-xs text-fg-muted">{gap.detail}</p></li>
          ))}
        </ul>
      )}
    </div>
  );
}
