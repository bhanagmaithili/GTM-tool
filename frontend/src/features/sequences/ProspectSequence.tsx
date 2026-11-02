import { ListPlus, OctagonX } from "lucide-react";
import { useState, type ReactNode } from "react";

import type { ProspectDetail } from "@/shared/api/generated/model";
import { useGetProspectSequences } from "@/shared/api/generated/sequences/sequences";
import { useGetCampaignTimeline } from "@/shared/api/generated/timeline/timeline";
import { TouchKey, TouchRow } from "@/features/timeline/TouchCircles";
import { formatNumber, formatRelative } from "@/shared/lib/format";
import { Button, ErrorState, Skeleton } from "@/shared/ui";
import { EnrollDialog } from "./EnrollDialog";
import { EnrollmentCard } from "./EnrollmentCard";
import type { TouchChannel } from "./LogTouchDialog";

function Stat({ label, value, sub }: { label: string; value: ReactNode; sub?: string | null }) {
  return (
    <div className="rounded-lg border border-line px-3 py-2">
      <div className="text-xs text-fg-muted">{label}</div>
      <div className={typeof value === "number" ? "text-lg font-semibold text-fg tabular-nums" : "truncate py-1 text-sm font-medium text-fg"}>{value}</div>
      {sub ? <div className="truncate text-xs text-fg-subtle">{sub}</div> : null}
    </div>
  );
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="flex flex-col gap-3">
      <h2 className="text-sm font-semibold text-fg">{title}</h2>
      {children}
    </section>
  );
}

interface Props {
  prospect: ProspectDetail;
  now: Date;
  onCallStep: (taskId: string) => void;
  onTouchStep: (channel: TouchChannel, taskId: string, initial?: string) => void;
}

/** Everything reaching this person: every touch so far, the sequence they're in step by step, and the ones before. */
export function ProspectSequence({ prospect, now, onCallStep, onTouchStep }: Props) {
  const data = useGetProspectSequences(prospect.id);
  const touches = useGetCampaignTimeline({ prospect_id: [prospect.id] });
  const [enrolling, setEnrolling] = useState(false);
  if (data.isLoading) return <Skeleton className="h-48" />;
  if (data.error || !data.data) {
    return <ErrorState title="Outreach didn't load" action={<Button onClick={() => void data.refetch()}>Try again</Button>} />;
  }
  const o = data.data;
  const e = o.engagement;
  const manual = e.emails_sent - e.automatic_emails;

  return (
    <div className="flex flex-col gap-6">
      {o.blocked ? (
        <p role="note" className="flex items-center gap-2 rounded-lg bg-warning-soft px-3 py-2 text-sm text-fg">
          <OctagonX aria-hidden className="size-4 shrink-0 text-warning" /> No more outreach to {prospect.name}: {o.blocked} Sequences refuse them.
        </p>
      ) : null}
      {touches.data?.rows[0]?.touches.length ? (
        <section aria-label="Every touch" className="flex flex-col gap-2">
          <TouchRow row={touches.data.rows[0]} />
          <TouchKey />
        </section>
      ) : null}
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 xl:grid-cols-5">
        <Stat
          label="Emails"
          value={e.emails_sent}
          sub={[e.automatic_emails ? `${formatNumber(e.automatic_emails)} by sequences, ${formatNumber(manual)} by hand` : null, e.replies ? `${formatNumber(e.replies)} replies` : null].filter(Boolean).join(" · ") || null}
        />
        <Stat label="Calls" value={e.calls} sub={`${formatNumber(e.connected_calls)} connected`} />
        <Stat label="LinkedIn" value={e.linkedin_touches} />
        <Stat label="WhatsApp" value={e.whatsapp_touches} />
        <Stat label="Last touch" value={e.last_touch_at ? formatRelative(e.last_touch_at, now) : "Never"} />
      </div>
      <Section title="Sequence">
        {o.current ? (
          <EnrollmentCard enrollment={o.current} prospectId={prospect.id} now={now} onCallStep={onCallStep} onTouchStep={onTouchStep} />
        ) : (
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-dashed border-line px-4 py-3 text-sm">
            <span className="text-fg-muted">
              {o.blocked ? "They can't join a sequence." : o.can_enroll ? "Not in a sequence right now." : "Not in a sequence. Their SDR, AE or an admin can add them."}
            </span>
            {o.can_enroll ? (
              <Button size="sm" variant="primary" onClick={() => setEnrolling(true)}>
                <ListPlus /> Add to a sequence
              </Button>
            ) : null}
          </div>
        )}
      </Section>
      {o.past.length ? (
        <Section title="Earlier sequences">
          {o.past.map((past) => (
            <details key={past.id} className="group">
              <summary className="cursor-pointer list-none text-sm text-fg-muted select-none hover:text-fg">
                <span className="font-medium text-fg">{past.sequence_name}</span> · {past.stop_label ?? past.status_label} · added {formatRelative(past.enrolled_at, now)}
              </summary>
              <div className="mt-2">
                <EnrollmentCard enrollment={past} prospectId={prospect.id} now={now} onCallStep={onCallStep} onTouchStep={onTouchStep} />
              </div>
            </details>
          ))}
        </Section>
      ) : null}
      {o.earlier_ai_drafts.length ? (
        <Section title="AI drafts from before sequences were rebuilt">
          <details className="rounded-lg border border-line">
            <summary className="cursor-pointer px-4 py-2.5 text-sm text-fg-muted select-none">
              {o.earlier_ai_drafts.length} email{o.earlier_ai_drafts.length === 1 ? "" : "s"}, read-only: copy anything you want into a sequence step
            </summary>
            <ol className="divide-y divide-line-subtle border-t border-line-subtle">
              {o.earlier_ai_drafts.map((draft, index) => (
                <li key={index} className="px-4 py-3">
                  {draft.subject ? <p className="text-sm font-medium text-fg">{draft.subject}</p> : null}
                  <p className="mt-1 text-sm whitespace-pre-wrap text-fg-muted">{draft.body}</p>
                </li>
              ))}
            </ol>
          </details>
        </Section>
      ) : null}
      {enrolling ? <EnrollDialog prospectIds={[prospect.id]} onClose={() => setEnrolling(false)} /> : null}
    </div>
  );
}
