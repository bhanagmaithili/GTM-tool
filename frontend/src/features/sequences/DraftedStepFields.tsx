import { Field, Segmented, Select, Switch, Textarea } from "@/shared/ui";
import type { DraftStep } from "./stepCopy";

interface Props {
  step: DraftStep;
  /** An email before this one: it can reply in the same thread. */
  afterEmail: boolean;
  onChange: (patch: Partial<DraftStep>) => void;
}

/** A reviewed campaign's email or LinkedIn step: what Studio should write for each person, for the rep to check. */
export function DraftedStepFields({ step, afterEmail, onChange }: Props) {
  const drafted = step.ai_draft !== false;
  return (
    <div className="flex flex-col gap-3">
      {step.kind === "linkedin" ? (
        <Segmented
          label="What it is"
          value={step.linkedin_category === "connection" ? "connection" : "dm"}
          onChange={(category) => onChange({ linkedin_category: category, condition: category === "connection" ? null : "linkedin_connected" })}
          options={[
            { value: "connection", label: "Connection request" },
            { value: "dm", label: "Message" },
          ]}
          className="self-start"
        />
      ) : null}
      <label className="flex items-center justify-between gap-3 text-sm text-fg">
        <span>
          Studio drafts it for each person
          <span className="block text-xs text-fg-muted">{drafted ? "It appears on Review & send the night before it's due, for you to read and approve." : "Your own words below, filled in for each person. You still check it before it goes."}</span>
        </span>
        <Switch label="Studio drafts it for each person" checked={drafted} onChange={(on) => onChange({ ai_draft: on })} />
      </label>
      {step.kind === "email" && afterEmail && drafted ? (
        <label className="flex items-center justify-between gap-3 text-sm text-fg">
          Reply in the same thread
          <Switch label="Reply in the same thread" checked={step.thread_reply !== false} onChange={(on) => onChange({ thread_reply: on })} />
        </label>
      ) : null}
      {drafted ? (
        <>
          <Field label="Goal" hint="What this step should do. For example: their pain, and one signal or research point.">
            <Textarea rows={3} maxLength={1000} value={step.goal ?? ""} onChange={(event) => onChange({ goal: event.target.value })} />
          </Field>
          <Field label="Prompt hint" hint="Anything else Studio should know for this step. Optional.">
            <Textarea rows={3} maxLength={4000} value={step.ai_instructions ?? ""} onChange={(event) => onChange({ ai_instructions: event.target.value || null })} />
          </Field>
        </>
      ) : null}
      {step.kind === "email" ? (
        <Field label="Sent from">
          <Select value={step.send_via === "personal" ? "personal" : "gmail_api"} onChange={(event) => onChange({ send_via: event.target.value as DraftStep["send_via"] })}>
            <option value="gmail_api">An outreach inbox</option>
            <option value="personal">My own Gmail, by hand</option>
          </Select>
        </Field>
      ) : null}
    </div>
  );
}
