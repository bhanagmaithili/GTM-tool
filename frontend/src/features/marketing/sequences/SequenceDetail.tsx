import { useQueryClient } from "@tanstack/react-query";
import { useCallback, useRef, useState } from "react";

import {
  getGetContentSequenceQueryKey,
  getListContentSequencesQueryKey,
  useApproveContentSequence,
  useChangeContentSequence,
  useGetContentSequence,
  usePauseContentSequence,
  usePutContentSequenceSteps,
  useSendBackContentSequence,
  useSubmitContentSequence,
} from "@/shared/api/generated/content/content";
import type { ContentSequenceDetail, TeamMember } from "@/shared/api/generated/model";
import { formatDate } from "@/shared/lib/format";
import { Button, Dialog, ErrorState, Field, Skeleton, Tag, Textarea, toast } from "@/shared/ui";
import { kindLabel } from "../review/pieces";
import { Approvers } from "./Approvers";
import { OwnerPicker } from "./OwnerPicker";
import { ApproveAudience, type ApproveAnswer } from "./ApproveAudience";
import { AudienceMotion } from "./AudienceMotion";
import { RunCard } from "./RunCard";
import { TargetEditor } from "@/features/controlpanel/TargetEditor";
import { rhythmText, SEQ_STATUS } from "./sequences";
import { StepsEditor } from "./StepsEditor";
import { ThemeRequest } from "./ThemeRequest";

const first = (s: ContentSequenceDetail) => `${s.approver?.id ?? ""}${s.approver_role ?? ""}${s.second_approver?.id ?? ""}${s.second_approver_role ?? ""}${s.approval_stage}`;

/** One sequence: its rhythm and approver, its steps, the buttons its status allows you, and its latest periods. */
export function SequenceDetail({ id, team, onClose }: { id: string; team: TeamMember[] | undefined; onClose: () => void }) {
  const sequence = useGetContentSequence(id);
  return (
    <Dialog open onOpenChange={(open) => !open && onClose()} side="right" title={sequence.data?.name ?? "Sequence"} description={sequence.data ? `Makes ${kindLabel(sequence.data.piece_kind).toLowerCase()}${sequence.data.program ? ` · ${sequence.data.program}` : ""}${sequence.data.channel ? ` · ${sequence.data.channel}` : ""}` : undefined}>
      {sequence.isLoading ? <Skeleton className="h-64" /> : sequence.error || !sequence.data ? <ErrorState title="Couldn't open this sequence" /> : <Body sequence={sequence.data} team={team} />}
    </Dialog>
  );
}

function Body({ sequence, team }: { sequence: ContentSequenceDetail; team: TeamMember[] | undefined }) {
  const queryClient = useQueryClient();
  const [note, setNote] = useState("");
  const putSteps = usePutContentSequenceSteps();
  const change = useChangeContentSequence();
  const drafts = useRef<{ theme: string | null; audience: { persona: string; motion: string } | null }>({ theme: null, audience: null });  // typed in the boxes above the steps but not saved yet
  const setTheme = useCallback((draft: string | null) => void (drafts.current.theme = draft), []);
  const setAudience = useCallback((draft: { persona: string; motion: string } | null) => void (drafts.current.audience = draft), []);
  const submit = useSubmitContentSequence();
  const approve = useApproveContentSequence();
  const back = useSendBackContentSequence();
  const pause = usePauseContentSequence();
  const [said, setSaid] = useState<ApproveAnswer>({ data: undefined, ready: true });  // the motion and persona picked on the approval screen
  const agentDrafts = sequence.step_list.some((step) => step.kind === "agent" && Boolean(step.agent));
  const busy = [putSteps, change, submit, approve, back, pause].some((m) => m.isPending);
  const status = SEQ_STATUS[sequence.status] ?? { label: sequence.status, color: "gray" as const };
  const refresh = () => {
    for (const key of [getGetContentSequenceQueryKey(sequence.id), getListContentSequencesQueryKey()]) void queryClient.invalidateQueries({ queryKey: key });
  };
  const run = async (action: () => Promise<unknown>, done: string, clear = false) => {
    try {
      await action();
      toast.success(done);
      if (clear) setNote("");
      refresh();
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "That didn't go through");
    }
  };

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm text-fg-muted">
        <Tag color={status.color}>{status.label}</Tag>
        <span>{sequence.rhythm_from_channel ? "Repeats: set by the channel (see Target)" : rhythmText(sequence.rhythm, sequence.interval_days)}, from {formatDate(sequence.start_date)}</span>
        <span>Owner {sequence.owner?.name ?? "nobody"}</span>
        {sequence.channel_id ? <span>Target: <TargetEditor channelId={sequence.channel_id} label={sequence.channel_target} count={sequence.channel_target_count} per={sequence.channel_target_per} canEdit={sequence.target_can_edit ?? false} onSaved={refresh} /></span> : null}
        {sequence.next_due ? <span>Next period {formatDate(sequence.next_due)}</span> : null}
      </div>
      <OwnerPicker key={`${sequence.id}:${sequence.owner?.id ?? ""}`} sequence={sequence} team={team} onSaved={refresh} />
      <Approvers key={`${sequence.id}:${first(sequence)}`} sequence={sequence} team={team} onSaved={refresh} />
      <ThemeRequest key={`${sequence.id}:${sequence.theme_request ?? ""}`} sequenceId={sequence.id} value={sequence.theme_request} canEdit={sequence.can_edit} approved={sequence.status === "approved"} onSaved={refresh} onDraft={setTheme} />
      <AudienceMotion key={`${sequence.id}:${sequence.persona ?? ""}:${sequence.motion ?? ""}`} sequenceId={sequence.id} persona={sequence.persona} motion={sequence.motion} canEdit={sequence.can_edit} approved={sequence.status === "approved"} onSaved={refresh} onDraft={setAudience} />
      <StepsEditor
        key={sequence.step_list.map((s) => s.id).join()}
        steps={sequence.step_list}
        team={team}
        canEdit={sequence.can_edit}
        program={sequence.program}
        channel={sequence.channel}
        saving={putSteps.isPending}
        onSave={(rows) => {
          const pending = { ...(drafts.current.theme !== null ? { theme_request: drafts.current.theme } : {}), ...(drafts.current.audience ?? {}) };  // what is typed above is saved with the steps, not lost
          const also = Object.keys(pending).length > 0;
          void run(async () => {
            if (also) await change.mutateAsync({ sequenceId: sequence.id, data: pending });
            await putSteps.mutateAsync({ sequenceId: sequence.id, data: rows });
          }, sequence.status === "approved" ? "Saved. It needs approving again" : also ? "Steps saved, with the audience, motion and theme you typed" : "Steps saved");
        }}
      />
      <div className="flex flex-wrap gap-2">
        {sequence.can_submit ? (
          <Button variant="primary" disabled={busy} onClick={() => void run(() => submit.mutateAsync({ sequenceId: sequence.id }), "Sent for approval")}>
            Send for approval
          </Button>
        ) : null}
        {sequence.can_edit && sequence.status === "approved" ? (
          <Button disabled={busy} onClick={() => void run(() => pause.mutateAsync({ sequenceId: sequence.id }), "Paused")}>
            Pause
          </Button>
        ) : null}
        {sequence.can_edit && !sequence.can_submit && ["draft", "paused"].includes(sequence.status) ? (
          <span className="self-center text-sm text-fg-muted">{!sequence.approver && !sequence.approver_role ? "Set an approver and add a step to send it for approval." : "Add a step to send it for approval."}</span>
        ) : null}
      </div>
      {sequence.can_approve ? (
        <>
          <Field label="Your note (needed to send it back)">
            <Textarea rows={3} value={note} onChange={(event) => setNote(event.target.value)} />
          </Field>
          <ApproveAudience key={`${sequence.id}:${sequence.persona ?? ""}:${sequence.motion ?? ""}`} motion={sequence.motion} persona={sequence.persona} needed={agentDrafts} onChange={setSaid} />
          <div className="flex flex-wrap gap-2">
            <Button variant="primary" disabled={busy || !said.ready} onClick={() => void run(() => approve.mutateAsync({ sequenceId: sequence.id, data: said.data ?? {} }), "Approved")}>
              Approve
            </Button>
            <Button disabled={busy || !note.trim()} onClick={() => void run(() => back.mutateAsync({ sequenceId: sequence.id, data: { note: note.trim() } }), "Sent back", true)}>
              Send back
            </Button>
          </div>
        </>
      ) : null}
      <section aria-label="Periods" className="flex flex-col gap-2">
        <h3 className="text-sm font-medium">Periods</h3>
        {sequence.runs.length === 0 ? (
          <p className="text-sm text-fg-muted">No period has started yet. Once the sequence is approved and the daily runner is on, each period gets its tasks and a draft piece here.</p>
        ) : (
          <ul className="flex flex-col gap-3">
            {sequence.runs.map((run) => (
              <RunCard key={run.id} run={run} onSaved={refresh} hasAgent={sequence.step_list.some((step) => step.kind === "agent" && Boolean(step.agent))} canStart={sequence.can_edit && sequence.status === "approved"} />
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}
