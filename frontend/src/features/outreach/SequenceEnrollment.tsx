import { CheckCircle2, Circle, CircleAlert, CircleDashed, CircleDot, Linkedin, Mail, Phone } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";

import { useListSequences } from "@/shared/api/generated/outreach/outreach";
import type { Enrollment, EnrollmentStep, ProspectOutreach } from "@/shared/api/generated/model";
import { addStepToInstantly, enrollProspect, unenroll } from "@/shared/api/legacyOutreach";
import { formatDateTime, formatRelative } from "@/shared/lib/format";
import { cn } from "@/shared/lib/cn";
import { Button, Select, Tag, toast, type TagColor } from "@/shared/ui";
import type { TouchChannel } from "./LogTouchDialog";
import { stepLabel } from "./sequenceLabels";

const STATE: Record<EnrollmentStep["state"], { label: string; color: TagColor; icon: typeof Circle }> = {
  done: { label: "Done", color: "green", icon: CheckCircle2 },
  due: { label: "Due", color: "blue", icon: CircleDot },
  overdue: { label: "Overdue", color: "red", icon: CircleAlert },
  upcoming: { label: "Upcoming", color: "gray", icon: Circle },
  skipped: { label: "Skipped", color: "gray", icon: CircleDashed },
};

const STATUS: Record<string, { label: string; color: TagColor }> = {
  active: { label: "In progress", color: "blue" },
  completed: { label: "Completed", color: "green" },
  removed: { label: "Taken out", color: "gray" },
  stopped: { label: "Stopped", color: "amber" },
};

const LINKEDIN_OUTCOME: Record<string, string> = { dm: "sent", follow_up: "follow_up", inmail: "inmail" };
const CHANNEL_ICON = { email: Mail, call: Phone, linkedin: Linkedin } as const;

interface Props {
  prospectId: string;
  outreach: ProspectOutreach;
  now: Date;
  onChanged: () => void;
  onCallStep: (taskId: string) => void;
  onTouchStep: (channel: TouchChannel, taskId: string, initial?: string) => void;
}

function StepAction({ step, onCallStep, onTouchStep, onChanged }: Pick<Props, "onCallStep" | "onTouchStep" | "onChanged"> & { step: EnrollmentStep }) {
  const [adding, setAdding] = useState(false);
  const taskId = step.task_id;
  if (!taskId || (step.state !== "due" && step.state !== "overdue")) return null;
  if (step.type === "call") return <Button size="sm" variant="primary" onClick={() => onCallStep(taskId)}>Call now</Button>;
  if (step.type === "linkedin") {
    return <Button size="sm" variant="primary" onClick={() => onTouchStep("linkedin", taskId, LINKEDIN_OUTCOME[step.linkedin_category ?? ""])}>Log LinkedIn</Button>;
  }
  if (step.send_via === "instantly") {
    const add = async () => {
      setAdding(true);
      try {
        await addStepToInstantly(taskId);
        toast.success("Added to the Instantly campaign", { description: "The step completes when Instantly sends it." });
        onChanged();
      } catch (error) {
        toast.error(error instanceof Error ? error.message : "Couldn't add them to the campaign");
      } finally {
        setAdding(false);
      }
    };
    return <Button size="sm" variant="primary" loading={adding} onClick={() => void add()}>Add to Instantly campaign</Button>;
  }
  return <Button size="sm" variant="primary" onClick={() => onTouchStep("email", taskId)}>Log the email</Button>;
}

function EnrollmentSteps({ enrollment, now, ...actions }: Omit<Props, "prospectId" | "outreach"> & { enrollment: Enrollment }) {
  return (
    <ol className="flex flex-col">
      {enrollment.steps.map((step) => {
        const state = STATE[step.state];
        const Icon = CHANNEL_ICON[step.type as keyof typeof CHANNEL_ICON] ?? Mail;
        const when = step.completed_at ?? step.due_at;
        return (
          <li key={step.number} className="flex items-start gap-3 border-l border-line py-2 pl-4 relative">
            <state.icon aria-hidden className={cn("absolute top-2.5 -left-2 size-4 bg-surface", step.state === "done" ? "text-success" : step.state === "overdue" ? "text-danger" : "text-fg-subtle")} />
            <div className="min-w-0 flex-1">
              <div className="flex flex-wrap items-center gap-1.5 text-sm">
                <span className="font-medium text-fg">Step {step.number}</span>
                <span className="inline-flex items-center gap-1 text-fg-muted">
                  <Icon aria-hidden className="size-3.5" /> {stepLabel(step)}
                </span>
                <Tag color={state.color}>{state.label}</Tag>
              </div>
              <p className="text-xs text-fg-muted">
                {when ? <span title={formatDateTime(when)}>{step.completed_at ? "Done" : "Due"} {formatRelative(when, now)}</span> : "Scheduled when the step before it is done"}
                {step.assignee ? ` · ${step.assignee.name}` : ""}
              </p>
            </div>
            {enrollment.status === "active" ? <StepAction step={step} {...actions} /> : null}
          </li>
        );
      })}
    </ol>
  );
}

/** Which reusable sequence they're in, where each step stands, and the step to do now. */
export function SequenceEnrollment({ prospectId, outreach, now, onChanged, onCallStep, onTouchStep }: Props) {
  const sequences = useListSequences({ query: { staleTime: 60_000 } });
  const [chosen, setChosen] = useState("");
  const [busy, setBusy] = useState(false);
  const current = outreach.enrollment;
  const active = current?.status === "active" ? current : null;

  const run = async (action: () => Promise<unknown>, done: string) => {
    setBusy(true);
    try {
      await action();
      toast.success(done);
      onChanged();
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "That didn't work");
    } finally {
      setBusy(false);
    }
  };

  return (
    <section aria-label="Sequence enrollment" className="flex flex-col gap-3">
      {active ? (
        <>
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-sm text-fg">
              In <strong>{active.sequence.name}</strong> · step {Math.min(active.current_step, active.total_steps)} of {active.total_steps}
            </span>
            <Tag color="blue">In progress</Tag>
            <span className="flex-1" />
            {outreach.can_edit ? (
              <Button size="sm" variant="ghost" disabled={busy} onClick={() => window.confirm(`Take them out of ${active.sequence.name}? The open step is dismissed.`) && void run(() => unenroll(active.id), "Taken out of the sequence")}>
                Take out
              </Button>
            ) : null}
          </div>
          <EnrollmentSteps enrollment={active} now={now} onChanged={onChanged} onCallStep={onCallStep} onTouchStep={onTouchStep} />
        </>
      ) : (
        <div className="flex flex-col gap-2">
          <p className="text-sm text-fg-muted">
            {outreach.stop_reason ? `Not in a sequence, and none can start: ${outreach.stop_reason}.` : "Not in a sequence. Each step lands in your Tasks when it's due."}
          </p>
          {outreach.can_edit && !outreach.stop_reason ? (
            <div className="flex flex-wrap items-center gap-2">
              <Select aria-label="Sequence to add them to" value={chosen} onChange={(event) => setChosen(event.target.value)} className="h-8 w-auto max-w-xs">
                <option value="">Pick a sequence…</option>
                {sequences.data?.map((sequence) => (
                  <option key={sequence.id} value={sequence.id} disabled={!sequence.step_count}>
                    {sequence.name} · {sequence.step_count} steps{sequence.shared ? " · team" : ""}
                  </option>
                ))}
              </Select>
              <Button size="sm" variant="primary" disabled={!chosen} loading={busy} onClick={() => void run(() => enrollProspect(prospectId, chosen), "Added to the sequence; step 1 is in Tasks")}>
                Add to sequence
              </Button>
              {sequences.data && !sequences.data.length ? (
                <Link to="/sequences" className="text-sm text-accent hover:underline">
                  Build your first sequence
                </Link>
              ) : null}
            </div>
          ) : null}
        </div>
      )}
      {[...(current && !active ? [current] : []), ...outreach.past_enrollments].map((past) => (
        <details key={past.id} className="rounded-md border border-line px-3 py-2 text-sm">
          <summary className="cursor-pointer text-fg-muted">
            {past.sequence.name} · <Tag color={STATUS[past.status]?.color ?? "gray"}>{STATUS[past.status]?.label ?? past.status}</Tag> · {formatRelative(past.enrolled_at, now)}
          </summary>
          <EnrollmentSteps enrollment={past} now={now} onChanged={onChanged} onCallStep={onCallStep} onTouchStep={onTouchStep} />
        </details>
      ))}
    </section>
  );
}
