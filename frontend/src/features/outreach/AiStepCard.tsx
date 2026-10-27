import { Copy, Linkedin, Mail, Pencil, Phone, Trash2 } from "lucide-react";
import { useState } from "react";

import type { AiStep } from "@/shared/api/generated/model";
import { updateAiSequence, updateAiStep } from "@/shared/api/legacyOutreach";
import { Button, Field, Input, Select, Tag, Textarea, toast } from "@/shared/ui";

const CHANNELS = [
  { value: "email", label: "Email", icon: Mail },
  { value: "call", label: "Call", icon: Phone },
  { value: "linkedin", label: "LinkedIn", icon: Linkedin },
] as const;

interface Props {
  step: AiStep;
  sequenceId: string;
  /** The previous step's day: this one can't go out earlier. */
  minDay: number;
  editable: boolean;
  removable: boolean;
  onSaved: () => void;
  onRemove: () => void;
}

/** One touch of the AI sequence: read it, copy it, or rewrite it before launch. */
export function AiStepCard({ step, sequenceId, minDay, editable, removable, onSaved, onRemove }: Props) {
  const [draft, setDraft] = useState<AiStep | null>(null);
  const [saving, setSaving] = useState(false);
  const [expanded, setExpanded] = useState(false);
  const channel = CHANNELS.find((c) => c.value === step.channel) ?? CHANNELS[0];

  const copy = () => {
    const text = step.channel === "email" && step.subject ? `Subject: ${step.subject}\n\n${step.body}` : step.body;
    void navigator.clipboard.writeText(text).then(() => toast.success("Copied"));
  };

  const save = async () => {
    if (!draft || !step.id) return;
    if (draft.delay_value < minDay) {
      toast.error(`Step ${step.number} can't go out before day ${minDay}, when the step before it does`);
      return;
    }
    setSaving(true);
    try {
      const email = draft.channel === "email";
      await updateAiStep(step.id, {
        channel: draft.channel as "email" | "call" | "linkedin",
        subject: email ? (draft.subject ?? "") : undefined,
        body: draft.body,
        delay_value: draft.delay_value,
      });
      // The first three emails also live on the sequence row, which older readers use.
      if (email && step.number <= 3) {
        await updateAiSequence(sequenceId, { [`subject_${step.number}`]: draft.subject ?? "", [`email_${step.number}`]: draft.body });
      }
      setDraft(null);
      toast.success(`Step ${step.number} saved`);
      onSaved();
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "The step didn't save");
    } finally {
      setSaving(false);
    }
  };

  if (draft) {
    return (
      <li className="flex flex-col gap-3 rounded-lg border border-accent p-3">
        <div className="grid gap-3 sm:grid-cols-[1fr_8rem]">
          <Field label="Channel">
            <Select value={draft.channel} onChange={(event) => setDraft({ ...draft, channel: event.target.value })}>
              {CHANNELS.map((c) => (
                <option key={c.value} value={c.value}>
                  {c.label}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Goes out on day">
            <Input type="number" min={minDay} value={draft.delay_value} onChange={(event) => setDraft({ ...draft, delay_value: Number(event.target.value) || 0 })} />
          </Field>
        </div>
        {draft.channel === "email" ? (
          <Field label="Subject">
            <Input value={draft.subject ?? ""} onChange={(event) => setDraft({ ...draft, subject: event.target.value })} />
          </Field>
        ) : null}
        <Field label={draft.channel === "email" ? "Email" : draft.channel === "call" ? "What to cover on the call" : "Message"}>
          <Textarea rows={8} value={draft.body} onChange={(event) => setDraft({ ...draft, body: event.target.value })} />
        </Field>
        <div className="flex gap-2">
          <Button size="sm" variant="primary" loading={saving} onClick={() => void save()}>
            Save step
          </Button>
          <Button size="sm" variant="ghost" disabled={saving} onClick={() => setDraft(null)}>
            Cancel
          </Button>
        </div>
      </li>
    );
  }

  return (
    <li className="flex flex-col gap-1.5 rounded-lg border border-line p-3">
      <div className="flex flex-wrap items-center gap-1.5 text-sm">
        <span className="font-medium text-fg">Step {step.number}</span>
        <Tag>
          <channel.icon aria-hidden className="size-3" /> {channel.label}
        </Tag>
        <span className="text-fg-muted">Day {step.delay_value}</span>
        <span className="flex-1" />
        <Button size="icon" variant="ghost" aria-label={`Copy step ${step.number}`} onClick={copy}>
          <Copy />
        </Button>
        {editable && step.id ? (
          <Button size="icon" variant="ghost" aria-label={`Edit step ${step.number}`} onClick={() => setDraft(step)}>
            <Pencil />
          </Button>
        ) : null}
        {editable && removable && step.id ? (
          <Button size="icon" variant="ghost" aria-label={`Remove step ${step.number}`} onClick={onRemove}>
            <Trash2 />
          </Button>
        ) : null}
      </div>
      {step.channel === "email" && step.subject ? <p className="text-sm font-medium text-fg">{step.subject}</p> : null}
      <p className={expanded ? "text-sm whitespace-pre-wrap text-fg-muted" : "line-clamp-4 text-sm whitespace-pre-wrap text-fg-muted"}>{step.body}</p>
      {step.body.length > 280 ? (
        <button type="button" onClick={() => setExpanded(!expanded)} className="self-start text-xs text-accent hover:underline">
          {expanded ? "Show less" : "Show all"}
        </button>
      ) : null}
    </li>
  );
}
