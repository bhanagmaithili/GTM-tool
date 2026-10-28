import { AlertTriangle, Sparkles } from "lucide-react";
import { useEffect, useState } from "react";

import {
  useDraftWithZippy,
  useEditStepEmail,
  useEstimateDrafts,
  useGetProspectSequences,
  useSendStepEmail,
  useSkipStep,
} from "@/shared/api/generated/sequences/sequences";
import { isApiError } from "@/shared/api/http";
import { Button, Dialog, Field, Input, Skeleton, Textarea, toast } from "@/shared/ui";
import { MergeChips } from "./MergeFields";
import { useFieldInsert } from "./useFieldInsert";
import { useRefreshSequences } from "./useRefreshSequences";

interface Props {
  prospectId: string;
  /** The step to open, or the task that stands for it (from My day or Tasks). */
  runId?: string | null;
  taskId?: string | null;
  onClose: () => void;
}

const failed = (fallback: string) => (error: unknown) => toast.error(isApiError(error) ? error.message : fallback);

/** One person's email before it goes: read it, change it, have Zippy draft it, then send it or skip it. */
export function ReviewEmailDialog({ prospectId, runId, taskId, onClose }: Props) {
  const refresh = useRefreshSequences();
  const sequences = useGetProspectSequences(prospectId);
  const enrollment = sequences.data?.current;
  const run = enrollment?.runs.find((r) => (runId ? r.id === runId : Boolean(taskId) && r.task_id === taskId));
  const [subject, setSubject] = useState<string | null>(null);
  const [body, setBody] = useState<string | null>(null);
  // The first email starts the thread, so it needs its own subject; later ones may reply in it.
  const firstEmail = Boolean(run && !enrollment?.runs.some((r) => r.kind === "email" && r.number < run.number));
  const shownSubject = subject ?? run?.subject ?? "";
  const shownBody = body ?? run?.body ?? "";
  const dirty = shownSubject !== (run?.subject ?? "") || shownBody !== (run?.body ?? "");
  const { bind, insert } = useFieldInsert({ subject: { value: shownSubject, set: setSubject }, body: { value: shownBody, set: setBody } });
  const done = (message: string, description?: string) => {
    refresh({ prospectId, sequenceId: enrollment?.sequence_id });
    toast.success(message, description ? { description } : undefined);
  };
  const edit = useEditStepEmail({ mutation: { onError: failed("Your changes didn't save") } });
  const send = useSendStepEmail({ mutation: { onError: failed("It didn't send") } });
  const skip = useSkipStep({ mutation: { onError: failed("It wasn't skipped") } });
  const zippy = useDraftWithZippy({ mutation: { onError: failed("Zippy couldn't draft it") } });
  const { mutate: estimate, data: cost } = useEstimateDrafts();
  const canDraft = Boolean(run?.id && run.can_draft);
  useEffect(() => {
    if (canDraft && run?.id) estimate({ data: { run_ids: [run.id] } });
  }, [canDraft, run?.id, estimate]);

  const save = async () => {
    if (!run?.id) return false;
    if (!shownBody.trim()) {
      toast.error("The email can't be empty");
      return false;
    }
    await edit.mutateAsync({ runId: run.id, data: { subject: shownSubject.trim() || null, body: shownBody } });
    return true;
  };
  const saveOnly = async () => {
    if (await save().catch(() => false)) {
      done("Saved for this person", run?.can_send ? "It waits on your My day until you send it." : "It goes when it's due, with your changes.");
      onClose();
    }
  };
  const saveAndSend = async () => {
    if (!run?.id) return;
    try {
      if (dirty && !(await save())) return;
      await send.mutateAsync({ runId: run.id });
      done("Sending", `It leaves ${enrollment?.sender ? `${enrollment.sender.name}'s` : "the sender's"} Gmail within a minute.`);
      onClose();
    } catch {
      // The mutation's own handler said what went wrong.
    }
  };
  const draft = () => {
    if (!run?.id) return;
    zippy.mutate(
      { data: { run_ids: [run.id] } },
      {
        onSuccess: () => {
          setSubject(null);
          setBody(null);
          done("Zippy drafted it", "Read it through and change anything before you send.");
        },
      },
    );
  };
  const skipIt = () => {
    if (!run?.id) return;
    skip.mutate(
      { runId: run.id },
      {
        onSuccess: () => {
          done("Skipped", "The next step carries on as planned.");
          onClose();
        },
      },
    );
  };
  const busy = edit.isPending || send.isPending || skip.isPending || zippy.isPending;

  return (
    <Dialog
      open
      onOpenChange={(open) => !open && !busy && onClose()}
      title={run ? `Step ${run.number}: email` : "Email"}
      description={enrollment ? `${enrollment.sequence_name} · from ${enrollment.sender?.name ?? "the sender"}'s Gmail` : undefined}
      className="w-[min(40rem,calc(100vw-2rem))]"
      footer={
        run?.can_edit ? (
          <>
            <Button variant="ghost" className="mr-auto" disabled={busy} onClick={skipIt}>
              Skip this email
            </Button>
            <Button disabled={busy || !dirty} loading={edit.isPending} onClick={() => void saveOnly()}>
              {run.can_send ? "Save for later" : "Save"}
            </Button>
            {run.can_send ? (
              <Button variant="primary" loading={send.isPending} disabled={busy || !shownBody.trim() || (firstEmail && !shownSubject.trim())} onClick={() => void saveAndSend()}>
                Send now
              </Button>
            ) : null}
          </>
        ) : undefined
      }
    >
      {sequences.isLoading ? (
        <Skeleton className="h-56" />
      ) : !run ? (
        <p className="text-sm text-fg-muted">This email isn&apos;t waiting any more: it was sent, skipped, or their sequence ended.</p>
      ) : (
        <div className="flex flex-col gap-3">
          {run.attention ? (
            <p role="alert" className="flex items-start gap-2 rounded-md bg-warning-soft px-3 py-2 text-sm text-fg">
              <AlertTriangle aria-hidden className="mt-0.5 size-4 shrink-0 text-warning" /> {run.attention}
            </p>
          ) : null}
          <fieldset disabled={!run.can_edit || busy} className="flex flex-col gap-3">
            <Field label="Subject" hint={shownSubject ? undefined : firstEmail ? "The first email needs a subject." : "Empty: it replies in the same thread as the email before."}>
              <Input {...bind("subject")} value={shownSubject} onChange={(event) => setSubject(event.target.value)} />
            </Field>
            <Field label="Email">
              <Textarea {...bind("body")} rows={12} value={shownBody} onChange={(event) => setBody(event.target.value)} />
            </Field>
            <MergeChips onInsert={insert} />
          </fieldset>
          {canDraft ? (
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-line px-3 py-2 text-sm">
              <span className="text-fg-muted">Zippy writes this email for each person from the step&apos;s notes.</span>
              <Button size="sm" variant="accent" loading={zippy.isPending} disabled={busy} onClick={draft}>
                <Sparkles /> Draft with Zippy{cost ? ` · about $${cost.estimate_usd.toFixed(3)}` : ""}
              </Button>
            </div>
          ) : null}
        </div>
      )}
    </Dialog>
  );
}
