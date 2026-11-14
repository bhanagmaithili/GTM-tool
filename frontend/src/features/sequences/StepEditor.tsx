import { AlertTriangle, Trash2 } from "lucide-react";
import type { ReactNode } from "react";

import type { InstantlyCampaign } from "@/shared/api/legacyOutreach";
import { cn } from "@/shared/lib/cn";
import { Button, Field, Input, Select, Textarea } from "@/shared/ui";
import { DraftedStepFields } from "./DraftedStepFields";
import { EmailFields, VariantFields } from "./EmailFields";
import { MergeChips } from "./MergeFields";
import { useFieldInsert } from "./useFieldInsert";
import { AiPieceCount, ViewVariables, WriteWithAi } from "./WriteWithAi";
import { CONDITIONS, KIND_ICON, KIND_TINT, repliesInThread, typeText, type Condition, type DraftStep } from "./stepCopy";

export interface Campaigns {
  data: InstantlyCampaign[] | undefined;
  failed: boolean;
}

interface Props {
  steps: DraftStep[];
  index: number;
  problems: string[];
  editable: boolean;
  /** A reviewed campaign: nothing goes on its own, and Studio can draft the words. */
  reviewed?: boolean;
  /** The sequence being edited, for "Write with AI". */
  sequenceId?: string;
  campaigns: Campaigns;
  onChange: (patch: Partial<DraftStep>) => void;
  onRemove: () => void;
  onDone: () => void;
}

const TASK_COPY: Record<string, { title: string; notes: string; placeholder: string }> = {
  call: { title: "Task name", notes: "Talking points", placeholder: "Mention the email. Ask how they roll out new tools today." },
  linkedin: { title: "Task name", notes: "Message to copy", placeholder: "Hi {{first_name}}, …" },
  whatsapp: { title: "Task name", notes: "Message", placeholder: "Hi {{first_name}}, …" },
  imessage: { title: "Task name", notes: "Message", placeholder: "Hi {{first_name}}, …" },
  video_pitch: { title: "Task name", notes: "Talking points and the message to send with it", placeholder: "Cover: how {{company}} could go live faster. Then: Hi {{first_name}}, I recorded a short video for you…" },
  task: { title: "What to do", notes: "Instructions", placeholder: "Record a 60-second video for {{first_name}} about {{company}}." },
};

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="flex flex-col gap-2">
      <h3 className="text-2xs font-medium tracking-wide text-fg-subtle uppercase">{title}</h3>
      {children}
    </section>
  );
}

function TaskFields({ step, onChange }: { step: DraftStep; onChange: (patch: Partial<DraftStep>) => void }) {
  const copy = TASK_COPY[step.kind] ?? TASK_COPY.task;
  const { bind, insert } = useFieldInsert({
    title: { value: step.title ?? "", set: (title: string) => onChange({ title }) },
    notes: { value: step.notes ?? "", set: (notes: string) => onChange({ notes }) },
  });
  return (
    <div className="flex flex-col gap-3">
      <Field label={copy.title} hint="It lands on your My day with this name when it's due.">
        <Input {...bind("title")} value={step.title ?? ""} onChange={(event) => onChange({ title: event.target.value })} />
      </Field>
      <Field label={copy.notes}>
        <Textarea {...bind("notes")} rows={5} value={step.notes ?? ""} onChange={(event) => onChange({ notes: event.target.value })} placeholder={copy.placeholder} />
      </Field>
      <MergeChips onInsert={insert} />
    </div>
  );
}

/** The selected step: when, what, only if, and (for emails) more options. Changes save into the draft on their own. */
export function StepEditor({ steps, index, problems, editable, reviewed = false, sequenceId, campaigns, onChange, onRemove, onDone }: Props) {
  const step = steps[index];
  const Icon = KIND_ICON[step.kind];
  const afterEmail = steps.slice(0, index).some((s) => s.kind === "email");
  const threadSubject = steps.slice(0, index).find((s) => s.kind === "email")?.subject?.trim() || null;
  const wait = step.wait_amount ?? 0;
  const next = index + 2 <= steps.length ? `step ${index + 2} still comes when it's due` : "the sequence ends";

  return (
    <div className="flex flex-col">
      <div className="flex items-center gap-2.5 border-b border-line-subtle px-4 py-3">
        <span aria-hidden className={cn("grid size-7 place-items-center rounded-md [&_svg]:size-4", KIND_TINT[step.kind])}>
          <Icon />
        </span>
        <div className="min-w-0">
          <p className="text-xs text-fg-muted">Step {index + 1}</p>
          <h2 className="truncate text-sm font-semibold text-fg">{typeText(step)}</h2>
        </div>
      </div>
      {problems.length ? (
        <ul className="mx-4 mt-3 flex flex-col gap-1 rounded-md bg-warning-soft px-3 py-2">
          {problems.map((problem) => (
            <li key={problem} className="flex items-start gap-1.5 text-xs text-fg">
              <AlertTriangle aria-hidden className="mt-px size-3.5 shrink-0 text-warning" /> {problem}
            </li>
          ))}
        </ul>
      ) : null}
      <fieldset disabled={!editable} className="flex min-w-0 flex-col gap-5 px-4 py-4">
        <Section title="When">
          <div className="flex flex-wrap items-center gap-2 text-sm text-fg">
            <span>{index === 0 ? "Start" : "Wait"}</span>
            <Input
              type="number"
              min={0}
              max={365}
              aria-label="How long"
              className="w-20"
              value={wait}
              onChange={(event) => onChange({ wait_amount: Math.min(365, Math.max(0, Math.round(Number(event.target.value) || 0))) })}
            />
            <Select aria-label="Unit" className="w-36" value={step.wait_unit ?? "business_days"} onChange={(event) => onChange({ wait_unit: event.target.value as DraftStep["wait_unit"] })}>
              <option value="business_days">business days</option>
              <option value="hours">hours</option>
              {step.wait_unit === "days" ? <option value="days">calendar days</option> : null}
            </Select>
            <span>{index === 0 ? "after they're added" : `after step ${index} is done`}</span>
          </div>
          <p className="text-xs text-fg-muted">
            {index === 0 ? "0 starts right away, in their next sending hours." : "0 means straight after the step before, the same day."} A send that would land outside
            their hours moves to the next opening.
          </p>
        </Section>
        <Section title="What">
          {reviewed && (step.kind === "email" || step.kind === "linkedin") ? <DraftedStepFields step={step} afterEmail={afterEmail} onChange={onChange} /> : null}
          {reviewed && editable && sequenceId && (step.kind === "email" || step.kind === "linkedin") ? (
            <WriteWithAi key={step.key} sequenceId={sequenceId} step={step} number={index + 1} inThread={afterEmail && step.thread_reply !== false} onChange={onChange} />
          ) : null}
          {reviewed && step.ai_draft !== false && (step.kind === "email" || step.kind === "linkedin") ? null : step.kind === "email" ? (
            <EmailFields step={step} afterEmail={afterEmail} threadSubject={threadSubject} reviewed={reviewed} onChange={onChange} />
          ) : step.kind === "instantly" ? (
            <Field
              label="Instantly campaign"
              hint={campaigns.failed ? "Couldn't reach Instantly. Check its key in Settings → Integrations." : "They join it with their name and company, and Instantly sends its emails from your sending domains."}
            >
              <Select value={step.instantly_campaign_id ?? ""} onChange={(event) => onChange({ instantly_campaign_id: event.target.value || null })}>
                <option value="">Pick a campaign…</option>
                {step.instantly_campaign_id && !campaigns.data?.some((c) => c.id === step.instantly_campaign_id) ? (
                  <option value={step.instantly_campaign_id}>The campaign picked earlier</option>
                ) : null}
                {campaigns.data?.map((campaign) => (
                  <option key={campaign.id} value={campaign.id}>
                    {campaign.name}
                  </option>
                ))}
              </Select>
            </Field>
          ) : (
            <TaskFields step={step} onChange={onChange} />
          )}
          {reviewed && step.ai_draft === false && (step.kind === "email" || step.kind === "linkedin") ? (
            <>
              <AiPieceCount step={step} />
              <ViewVariables />
            </>
          ) : null}
        </Section>
        <Section title="Only if">
          <Select aria-label="Only if" value={step.condition ?? ""} onChange={(event) => onChange({ condition: (event.target.value || null) as Condition | null })}>
            <option value="">Everyone gets this step</option>
            {CONDITIONS.map((condition) => (
              <option key={condition.value} value={condition.value}>
                Only if {condition.label}
              </option>
            ))}
          </Select>
          <p className="text-xs text-fg-muted">
            {step.condition
              ? `Checked when it's due. If it isn't true for them, this step is skipped and ${next}.${step.condition.includes("linkedin_") ? " It reads the LinkedIn status reps log on the prospect." : ""}`
              : "Checked when it's due; pick a condition to skip this step for some people."}
          </p>
        </Section>
        {step.kind === "email" && !reviewed ? (
          <details className="group rounded-md border border-line">
            <summary className="cursor-pointer px-3 py-2 text-sm text-fg-muted select-none hover:text-fg">More options</summary>
            <div className="border-t border-line-subtle px-3 py-3">
              <VariantFields step={step} threaded={repliesInThread(steps, index)} onChange={onChange} />
            </div>
          </details>
        ) : null}
      </fieldset>
      {editable ? (
        <div className="flex items-center justify-between gap-2 border-t border-line px-4 py-3">
          <Button variant="ghost" className="text-danger hover:text-danger" onClick={onRemove}>
            <Trash2 /> Delete step
          </Button>
          <Button variant="primary" onClick={onDone}>
            Done
          </Button>
        </div>
      ) : null}
    </div>
  );
}
