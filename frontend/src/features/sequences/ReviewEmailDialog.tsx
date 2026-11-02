import { AlertTriangle, ExternalLink, Sparkles } from "lucide-react";
import { useEffect, useState } from "react";

import { gmailDraft } from "@/features/prospects/links";
import { MessageCheckBox } from "@/features/reach/MessageCheckBox";
import { SendingFrom, SignedWith } from "@/features/reach/SendingFrom";
import { useMessageCheck } from "@/features/reach/useMessageCheck";
import { useToneGate } from "@/features/reach/useToneGate";
import { useGetProspect, useGetProspectReach } from "@/shared/api/generated/prospects/prospects";
import {
  useDraftWithZippy,
  useEditStepEmail,
  useEstimateDrafts,
  useGetProspectSequences,
  useSendStepEmail,
  useSkipStep,
} from "@/shared/api/generated/sequences/sequences";
import { isApiError } from "@/shared/api/http";
import { setTaskStatus } from "@/shared/api/legacyWork";
import { Button, Dialog, Field, Input, MessageEditor, Skeleton, toast } from "@/shared/ui";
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
  const [inGmail, setInGmail] = useState(false);
  const [marking, setMarking] = useState(false);
  const prospect = useGetProspect(prospectId);
  const reach = useGetProspectReach(prospectId, { query: { staleTime: 30_000 } });
  const stopped = reach.data && !reach.data.email.live ? reach.data.email.reason : null;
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
      const read = await tone.pass(shownBody);
      if (!read.go) return;
      await send.mutateAsync({ runId: run.id });
      done("Sending", `It leaves ${enrollment?.sender ? `${enrollment.sender.name}'s` : "the sender's"} Gmail within a minute.${read.didntRun ? " The tone read didn't run." : ""}`);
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
  // Sent by hand, the step is finished: left open, it would go a second time from here.
  const markSent = async () => {
    if (!run?.task_id) return;
    setMarking(true);
    try {
      await setTaskStatus(run.task_id, "completed");
      done("Marked sent", "You sent it from Gmail, and it lands on their timeline by itself within about 10 minutes. The next step carries on.");
      onClose();
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "It wasn't marked sent");
    } finally {
      setMarking(false);
    }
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
  const reads = useMessageCheck(shownBody, "email", prospectId, Boolean(run?.can_edit));
  const tone = useToneGate("email", prospectId);
  const held = Boolean(reads?.stops.length);
  const busy = edit.isPending || send.isPending || skip.isPending || zippy.isPending || marking;
  const toEmail = prospect.data?.email;

  return (
    <Dialog
      open
      onOpenChange={(open) => !open && !busy && onClose()}
      title={run ? `Step ${run.number}: email` : "Email"}
      description={enrollment?.sequence_name}
      aside={enrollment ? <SendingFrom from={{ kind: "own", email: enrollment.sender_email ?? null, note: enrollment.sender_email ? null : `${enrollment.sender?.name ?? "The sender"}'s Gmail isn't connected.` }} /> : null}
      className="w-[min(44rem,calc(100vw-2rem))]"
      footer={
        run?.can_edit ? (
          <>
            <Button variant="ghost" className="mr-auto" disabled={busy} onClick={skipIt}>
              Skip this email
            </Button>
            <Button disabled={busy || !dirty} loading={edit.isPending} onClick={() => void saveOnly()}>
              {run.can_send ? "Save for later" : "Save"}
            </Button>
            {run.can_send && run.task_id && toEmail && !stopped ? (
              <Button asChild variant="ghost">
                <a href={gmailDraft({ to: [toEmail], subject: shownSubject, body: shownBody })} target="_blank" rel="noreferrer" onClick={() => setInGmail(true)}>
                  Open in Gmail <ExternalLink aria-hidden />
                </a>
              </Button>
            ) : null}
            {inGmail ? (
              <Button variant="primary" loading={marking} disabled={busy} onClick={() => void markSent()}>
                Mark sent
              </Button>
            ) : null}
            {run.can_send && !stopped ? (
              <Button variant={inGmail ? "secondary" : "primary"} loading={send.isPending} disabled={busy || held || !shownBody.trim() || (firstEmail && !shownSubject.trim())} onClick={() => void saveAndSend()}>
                {tone.reading ? "Reading the tone…" : tone.anyway(shownBody) ? "Send anyway" : "Send now"}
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
          {stopped ? (
            <p role="alert" className="rounded-md bg-warning-soft px-3 py-2 text-sm text-fg">
              {stopped} Nothing can be sent to them from the CRM.
            </p>
          ) : null}
          {inGmail ? (
            <p role="status" className="rounded-md bg-surface-overlay px-3 py-2 text-sm text-fg">
              Sent it from Gmail? Mark it sent, so this step doesn't send it a second time.
            </p>
          ) : null}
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
              <MessageEditor {...bind("body")} minRows={12} aria-label="Message" value={shownBody} onChange={setBody} />
            </Field>
            <MergeChips onInsert={insert} />
          </fieldset>
          <SignedWith signature={enrollment?.sender_signature} />
          <MessageCheckBox check={reads} onTake={setBody} tone={{ reading: tone.reading, flags: tone.shown(shownBody)?.flags, note: tone.shown(shownBody)?.note }} />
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
