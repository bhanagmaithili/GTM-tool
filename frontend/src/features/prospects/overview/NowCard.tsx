import { ListPlus, MessageSquare, Phone } from "lucide-react";

import { useGetProspectEngagement } from "@/shared/api/generated/prospects/prospects";
import { useGetProspectSequences } from "@/shared/api/generated/sequences/sequences";
import type { EngagementTouch, ProspectDetail, ProspectOptions } from "@/shared/api/generated/model";
import { formatRelative, humanize } from "@/shared/lib/format";
import { Button, Skeleton } from "@/shared/ui";
import type { TouchChannel } from "@/features/sequences/LogTouchDialog";
import { OptionTag } from "../ProspectCells";
import { ProspectReviewActions } from "../ProspectReviewActions";
import { primaryAction } from "./nextStep";

const STEP_WORDS: Record<string, string> = { linkedin: "LinkedIn", whatsapp: "WhatsApp" };
const touch = (t: EngagementTouch | null | undefined, now: Date) => (t ? `${t.label} ${formatRelative(t.at, now)}` : null);

interface Props {
  prospect: ProspectDetail;
  options: ProspectOptions | undefined;
  now: Date;
  canCall: boolean;
  canEdit: boolean;
  isOwner: boolean;
  reviewer: boolean;
  onCall: () => void;
  onCallStep: (taskId: string) => void;
  onTouchStep: (channel: TouchChannel, taskId: string) => void;
  onSequence: () => void;
  onComment: () => void;
}

/** Where they stand: how it's going, the last touch either way, what's planned, and the one thing to do next. */
export function NowCard({ prospect: p, options, now, canCall, canEdit, isOwner, reviewer, onCall, onCallStep, onTouchStep, onSequence, onComment }: Props) {
  const engagement = useGetProspectEngagement(p.id);
  const sequences = useGetProspectSequences(p.id);
  if (engagement.isLoading || sequences.isLoading) return <Skeleton className="h-28 rounded-xl" />;
  const e = engagement.data;
  const o = sequences.data;
  const current = o?.current ?? null;
  const due = current?.runs.find((run) => run.task_id && run.status === "waiting" && run.kind !== "email" && run.kind !== "instantly");
  const followupDue = Boolean(p.next_followup_at && new Date(p.next_followup_at).getTime() < now.getTime() + 86_400_000);
  const overdue = Boolean(p.next_followup_at && new Date(p.next_followup_at) < now);
  const action = primaryAction({
    dnc: p.do_not_contact,
    canCall,
    canEdit,
    isOwner,
    reviewer,
    hasPhone: Boolean(p.phone),
    pendingReview: p.prospect_status === "pending_review",
    followupDue,
    dueStep: due?.task_id ? { taskId: due.task_id, channel: due.kind } : undefined,
    inSequence: Boolean(current),
    canEnroll: Boolean(o?.can_enroll),
    calls: p.calls,
  });
  const untouched = !current && (!e || e.state === "not_started");
  const us = touch(e?.last_rep, now);
  const them = touch(e?.last_client, now);

  const button =
    action?.kind === "review" ? (
      <ProspectReviewActions prospectId={p.id} sdrId={p.sdr?.id} ownerId={p.owner?.id} name={p.name} account={p.account ? { id: p.account.id, name: p.account.name } : null} />
    ) : action?.kind === "call" ? (
      // The header already has an ink Call, so this one only stands out when a follow-up is due.
      <Button size="sm" variant={action.label === "Call: follow-up due" ? "primary" : "secondary"} data-tour="prospect-now-primary" onClick={onCall}>
        <Phone /> {action.label}
      </Button>
    ) : action?.kind === "step" ? (
      <Button size="sm" variant="primary" data-tour="prospect-now-primary" onClick={() => (action.channel === "call" ? onCallStep(action.taskId) : onTouchStep(action.channel as TouchChannel, action.taskId))}>
        Do the step: {STEP_WORDS[action.channel] ?? humanize(action.channel)}
      </Button>
    ) : action?.kind === "sequence" ? (
      <Button size="sm" variant="primary" data-tour="prospect-now-primary" onClick={onSequence}>
        <ListPlus /> Add to a sequence
      </Button>
    ) : action?.kind === "comment" ? (
      <Button size="sm" data-tour="prospect-now-primary" onClick={onComment}>
        <MessageSquare /> Add a comment
      </Button>
    ) : null;

  return (
    <section data-tour="prospect-now" aria-label="Where it stands" className="flex flex-col gap-1.5 rounded-xl bg-surface-raised p-4 shadow-card">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0 flex-1 basis-56">
          <h2 className="mb-1 text-xs font-medium tracking-wide text-fg-subtle uppercase">Where it stands</h2>
          {untouched ? (
            <p className="text-sm text-fg">Not started. Nobody has reached them yet.</p>
          ) : e ? (
            <p className="text-sm">
              <span className={e.state === "waiting_on_us" ? "font-medium text-warning" : "font-medium text-fg-muted"}>{e.label}</span>
              {e.reason ? <span className="text-fg-muted"> · {e.reason}</span> : null}
            </p>
          ) : null}
        </div>
        {button}
      </div>
      {!untouched && e?.state !== "not_started" ? (
        <p className="text-sm text-fg-muted">
          {us ? `Us: ${us}` : "Nothing from us yet"} · {them ? `Them: ${them}` : "Nothing from them yet"}
        </p>
      ) : null}
      <p className="flex flex-wrap gap-x-1.5 text-sm text-fg-muted">
        <span>
          {current ? `Sequence: ${current.sequence_name} · ${current.status_label}${current.reviewed ? " · drafts wait on Review & send" : " · sends automatically"}` : "Sequence: not in one"}
        </span>
        {p.next_followup_at ? <span className={overdue ? "text-danger" : undefined}>· Follow-up: {formatRelative(p.next_followup_at, now)}</span> : null}
        {e?.next_meeting ? <span>· Next meeting: {formatRelative(e.next_meeting.at, now)}</span> : null}
      </p>
      {p.status_reason?.trim() ? (
        <p className="flex flex-wrap items-center gap-1.5 text-xs text-fg-muted">
          <OptionTag options={options?.statuses} value={p.status} dot /> {p.status_reason}
        </p>
      ) : null}
    </section>
  );
}
