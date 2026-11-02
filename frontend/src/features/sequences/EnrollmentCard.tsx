import { Pause, Play, UserMinus } from "lucide-react";
import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";

import type { EnrollmentView } from "@/shared/api/generated/model";
import { usePauseEnrollment, useRemoveEnrollment, useResumeEnrollment, useRetryStep, useSetReplyTone, useSkipStep } from "@/shared/api/generated/sequences/sequences";
import { isApiError } from "@/shared/api/http";
import { formatDateTime, formatRelative } from "@/shared/lib/format";
import { Button, Segmented, Tag, toast } from "@/shared/ui";
import { ENROLLMENT_COLOR, REPLY_TONES, type ReplyTone } from "./labels";
import type { TouchChannel } from "./LogTouchDialog";
import { ReviewEmailDialog } from "./ReviewEmailDialog";
import { RunRow } from "./RunRow";
import { useRefreshSequences } from "./useRefreshSequences";
import { PauseCampaignDialog, ResumeCampaignDialog } from "@/features/outreach/PauseDialogs";

interface Props {
  enrollment: EnrollmentView;
  prospectId: string;
  now: Date;
  onCallStep: (taskId: string) => void;
  onTouchStep: (channel: TouchChannel, taskId: string, initial?: string) => void;
}

/** One sequence a person is (or was) in: whose mailbox, every step done and to come, and pause, resume or take out. */
export function EnrollmentCard({ enrollment: e, prospectId, now, onCallStep, onTouchStep }: Props) {
  const refreshSequences = useRefreshSequences();
  const [params] = useSearchParams();
  const focus = params.get("step");
  // Arriving from a link to a late email, it's already open. The rep still reads it and sends it.
  const [reviewing, setReviewing] = useState<string | null>(() => {
    const run = e.runs.find((r) => r.id === focus);
    return params.get("open") && run?.kind === "email" && (run.can_send || run.can_edit) ? run.id : null;
  });
  const [pausing, setPausing] = useState(false);
  const [resuming, setResuming] = useState(false);
  const refresh = () => refreshSequences({ prospectId, sequenceId: e.sequence_id });
  const options = { mutation: { onSuccess: refresh, onError: (error: unknown) => toast.error(isApiError(error) ? error.message : "That didn't work") } };
  const pause = usePauseEnrollment(options);
  const resume = useResumeEnrollment(options);
  const remove = useRemoveEnrollment(options);
  const skip = useSkipStep(options);
  const retry = useRetryStep(options);
  const tone = useSetReplyTone(options);
  const open = e.status === "active" || e.status === "paused";
  const busy = pause.isPending || resume.isPending || remove.isPending;

  return (
    <div className="rounded-lg border border-line">
      {pausing ? (
        <PauseCampaignDialog
          target={{ enrollmentId: e.id, name: "this person" }}
          onClose={() => setPausing(false)}
          onDone={() => {
            setPausing(false);
            refresh();
          }}
        />
      ) : null}
      {resuming && e.campaign_pause_id ? (
        <ResumeCampaignDialog
          pauseId={e.campaign_pause_id}
          name="this person"
          onClose={() => setResuming(false)}
          onDone={() => {
            setResuming(false);
            refresh();
          }}
        />
      ) : null}
      <div className="flex flex-wrap items-start justify-between gap-x-4 gap-y-2 border-b border-line-subtle px-4 py-3">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <Link to={`/sequences/${e.sequence_id}`} className="font-medium text-fg hover:underline">
              {e.sequence_name}
            </Link>
            {e.version ? <span className="text-xs text-fg-subtle">v{e.version}</span> : null}
            <Tag color={ENROLLMENT_COLOR[e.status] ?? "gray"} dot>
              {e.stop_label && !open ? e.stop_label : e.status_label}
            </Tag>
          </div>
          <p className="mt-0.5 text-xs text-fg-muted">
            {e.sender ? `From ${e.sender.name}'s Gmail · ` : ""}Added {formatRelative(e.enrolled_at, now)}
            {e.status === "paused" ? ` · Paused${e.paused_until ? ` until ${formatDateTime(e.paused_until)}` : ""}${e.pause_reason ? `: ${e.pause_reason}` : ""}` : ""}
          </p>
        </div>
        {open ? (
          <div className="flex flex-wrap items-center gap-1.5">
            {e.reviewed ? (
              e.status === "active" ? (
                <Button size="sm" disabled={busy} onClick={() => setPausing(true)}>
                  <Pause /> Pause campaign
                </Button>
              ) : e.campaign_pause_id ? (
                <Button size="sm" disabled={busy} onClick={() => setResuming(true)}>
                  <Play /> Resume
                </Button>
              ) : null
            ) : e.status === "active" ? (
              <Button size="sm" disabled={busy} onClick={() => pause.mutate({ enrollmentId: e.id }, { onSuccess: () => toast.success("Paused") })}>
                <Pause /> Pause
              </Button>
            ) : (
              <Button size="sm" disabled={busy} onClick={() => resume.mutate({ enrollmentId: e.id }, { onSuccess: () => toast.success("Resumed") })}>
                <Play /> Resume
              </Button>
            )}
            <Button size="sm" variant="ghost" disabled={busy} onClick={() => remove.mutate({ enrollmentId: e.id }, { onSuccess: () => toast.success("Taken out of the sequence") })}>
              <UserMinus /> Take out
            </Button>
          </div>
        ) : null}
      </div>
      {e.replied_at ? (
        <div className="flex flex-wrap items-center gap-x-3 gap-y-2 border-b border-line-subtle px-4 py-2.5 text-sm">
          <span className="text-fg">Replied {formatRelative(e.replied_at, now)}. How did it go?</span>
          <Segmented
            label="Their reply"
            value={(e.reply_tone ?? "") as ReplyTone | ""}
            onChange={(value) => tone.mutate({ enrollmentId: e.id, data: { tone: value === e.reply_tone ? null : (value as ReplyTone) } })}
            options={REPLY_TONES.map((t) => ({ value: t.value, label: t.label }))}
            disabled={tone.isPending}
          />
        </div>
      ) : null}
      <ol className="divide-y divide-line-subtle px-4">
        {e.runs.map((run) => (
          <RunRow
            key={`${run.number}-${run.id ?? "next"}`}
            run={run}
            prospectId={prospectId}
            live={open}
            focused={Boolean(run.id) && run.id === focus}
            onReview={setReviewing}
            onSkip={(runId) => skip.mutate({ runId }, { onSuccess: () => toast.success("Skipped; the next step carries on") })}
            onRetry={(runId) => retry.mutate({ runId }, { onSuccess: () => toast.success("Trying again in a minute") })}
            onCallStep={onCallStep}
            onTouchStep={onTouchStep}
            onChanged={refresh}
          />
        ))}
      </ol>
      {reviewing ? <ReviewEmailDialog prospectId={prospectId} runId={reviewing} onClose={() => setReviewing(null)} /> : null}
    </div>
  );
}
