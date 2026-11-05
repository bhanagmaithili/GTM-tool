import { LinkedInProgressLine } from "@/features/outreach/LinkedInProgressLine";
import { anyWaiting, POLL_WHILE_WAITING } from "@/features/outreach/linkedinProgress";
import { useGetContactDeliveries } from "@/shared/api/generated/outreach/outreach";
import { formatDateTime } from "@/shared/lib/format";
import { Tag } from "@/shared/ui";
import { deliveryLine, STATE_COLORS, STATE_LABELS } from "./deliveryWords";

/** Each step that's been approved for this person, where it stands, and every try at it (spec 40.4). */
export function StepDeliveries({ prospectId, now }: { prospectId: string; now: Date }) {
  const { data } = useGetContactDeliveries(prospectId, { query: { refetchInterval: (state) => (anyWaiting(state.state.data?.steps) ? POLL_WHILE_WAITING : false) } });
  if (!data?.steps.length) return null;
  return (
    <section aria-label="Delivery" className="flex flex-col gap-3">
      <h2 className="text-sm font-semibold text-fg">Delivery</h2>
      <ul className="flex flex-col divide-y divide-line-subtle rounded-lg border border-line">
        {data.steps.map((step) => (
          <li key={step.id} className="flex flex-col gap-1 p-3">
            <div className="flex flex-wrap items-center gap-2 text-sm">
              <span className="font-medium text-fg">
                {step.channel_label}
                {step.step_index ? ` · step ${step.step_index}` : ""}
              </span>
              <Tag color={STATE_COLORS[step.state] ?? "gray"}>{STATE_LABELS[step.state] ?? step.state}</Tag>
            </div>
            <LinkedInProgressLine item={step} now={now} />
            <p className="text-sm break-words text-fg-muted">{deliveryLine(step, now)}</p>
            {step.attempts.length ? (
              <ul className="mt-1 flex flex-col gap-0.5 text-xs text-fg-muted">
                {step.attempts.map((attempt) => (
                  <li key={`${attempt.attempt_no}:${attempt.started_at}`} className="break-words">
                    {formatDateTime(attempt.finished_at ?? attempt.started_at)}: {attempt.result}
                    {attempt.reason ? `, ${attempt.reason}` : ""}
                    {attempt.inbox_email ? ` (${attempt.inbox_email})` : ""}
                  </li>
                ))}
              </ul>
            ) : null}
          </li>
        ))}
      </ul>
    </section>
  );
}
