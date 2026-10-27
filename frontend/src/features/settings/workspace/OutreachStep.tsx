import { Linkedin, Mail, Phone, X } from "lucide-react";

import type { Channel } from "@/shared/api/legacySettings";
import { Button, Input, Segmented, Textarea } from "@/shared/ui";

/** One touch in the sequence: when it happens, on which channel, and what the AI writes for it. */
export interface StepDraft {
  key: string;
  day: number;
  channel: Channel;
  label: string;
  goal: string;
  subject_hint: string;
  prompt_hint: string;
  body_template: string;
}

const ICON = { email: Mail, call: Phone, linkedin: Linkedin };

interface Props {
  step: StepDraft;
  index: number;
  /** The day the step before happens; this one can't be earlier. */
  after: number | null;
  disabled: boolean;
  canRemove: boolean;
  onChange: (step: StepDraft) => void;
  onRemove: () => void;
}

export function OutreachStep({ step, index, after, disabled, canRemove, onChange, onRemove }: Props) {
  const Icon = ICON[step.channel];
  const early = after !== null && step.day < after;
  return (
    <li className="flex flex-col gap-2 px-4 py-3">
      <div className="flex flex-wrap items-center gap-2">
        <span className="inline-flex size-7 items-center justify-center rounded-full bg-surface-overlay text-xs font-medium text-fg">{index + 1}</span>
        <Icon aria-hidden className="size-4 text-fg-muted" />
        <Input
          aria-label={`Step ${index + 1} name`}
          placeholder={`Step ${index + 1}`}
          value={step.label}
          disabled={disabled}
          onChange={(event) => onChange({ ...step, label: event.target.value })}
          className="h-8 min-w-40 flex-1"
        />
        <label className="flex items-center gap-1.5 text-xs text-fg-muted">
          Day
          <Input
            type="number"
            aria-label={`Step ${index + 1} day`}
            min={0}
            max={365}
            value={step.day}
            disabled={disabled}
            onChange={(event) => onChange({ ...step, day: Math.max(0, Math.min(365, Math.round(Number(event.target.value) || 0))) })}
            className="h-8 w-20 tabular-nums"
          />
        </label>
        <Segmented
          label={`Step ${index + 1} channel`}
          value={step.channel}
          disabled={disabled}
          onChange={(channel) => onChange({ ...step, channel })}
          options={[
            { value: "email", label: "Email" },
            { value: "call", label: "Call" },
            { value: "linkedin", label: "LinkedIn" },
          ]}
        />
        {canRemove ? (
          <Button size="icon" variant="ghost" aria-label={`Remove step ${index + 1}`} disabled={disabled} onClick={onRemove}>
            <X />
          </Button>
        ) : null}
      </div>
      {early ? <p className="ml-9 text-xs text-danger">{`Day ${step.day} is before the step above (day ${after}). Steps run in order.`}</p> : null}
      <div className="ml-9 grid gap-2 sm:grid-cols-2">
        <Input
          aria-label={`Step ${index + 1} goal`}
          placeholder="Goal, e.g. get a reply about their current process"
          value={step.goal}
          disabled={disabled}
          onChange={(event) => onChange({ ...step, goal: event.target.value })}
          className="h-8 text-sm"
        />
        {step.channel === "email" ? (
          <Input
            aria-label={`Step ${index + 1} subject`}
            placeholder="Subject idea, e.g. Quick question about {{company_name}}"
            value={step.subject_hint}
            disabled={disabled}
            onChange={(event) => onChange({ ...step, subject_hint: event.target.value })}
            className="h-8 text-sm"
          />
        ) : (
          <span />
        )}
        <Input
          aria-label={`Step ${index + 1} instructions`}
          placeholder="Extra instructions for this step (optional)"
          value={step.prompt_hint}
          disabled={disabled}
          onChange={(event) => onChange({ ...step, prompt_hint: event.target.value })}
          className="h-8 text-sm sm:col-span-2"
        />
        <Textarea
          aria-label={`Step ${index + 1} example`}
          placeholder="An example the AI should follow (optional). {{first_name}} and {{company_name}} are filled in."
          value={step.body_template}
          disabled={disabled}
          rows={3}
          onChange={(event) => onChange({ ...step, body_template: event.target.value })}
          className="text-sm sm:col-span-2"
        />
      </div>
    </li>
  );
}
