import { Plus } from "lucide-react";

import type { CallOptions } from "@/shared/api/generated/model";
import { cn } from "@/shared/lib/cn";
import { Field, Input, Textarea } from "@/shared/ui";
import { needsFollowUp } from "./callRules";
import { DispositionPicker } from "./DispositionPicker";
import type { CallDraft } from "./useLogCall";

interface Props {
  options: CallOptions | undefined;
  draft: CallDraft;
  onChange: (patch: Partial<CallDraft>) => void;
  onDisposition: (value: string) => void;
  forDeal: boolean;
}

/** What happened on the line, the disposition, what's next and the notes. */
export function CallForm({ options, draft, onChange, onDisposition, forDeal }: Props) {
  const followUpRequired = needsFollowUp(options?.dispositions, draft.disposition);
  const addChip = (chip: string) => onChange({ notes: draft.notes.trim() ? `${draft.notes.trimEnd()}\n${chip}` : chip });
  return (
    <div className="flex flex-col gap-4">
      <div>
        <div className="mb-1 text-xs font-medium text-fg-muted">What happened</div>
        <div role="radiogroup" aria-label="Call outcome" className="grid grid-cols-2 gap-1.5 sm:grid-cols-4">
          {options?.outcomes.map((outcome) => {
            const active = draft.outcome === outcome.value;
            return (
              <button
                key={outcome.value}
                type="button"
                role="radio"
                aria-checked={active}
                title={outcome.hint ?? undefined}
                onClick={() => onChange({ outcome: outcome.value })}
                className={cn(
                  "h-8 rounded-md border text-sm transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
                  active ? "border-accent bg-accent-soft font-medium text-fg" : "border-line text-fg-muted hover:text-fg",
                )}
              >
                {outcome.label}
              </button>
            );
          })}
        </div>
      </div>

      <DispositionPicker options={options?.dispositions} value={draft.disposition} onChange={onDisposition} />

      {followUpRequired || forDeal ? (
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label={followUpRequired ? "Follow up on (required)" : "Follow up on"} hint={followUpRequired ? "A reminder is set for you." : undefined}>
            <Input type="datetime-local" value={draft.followUp} onChange={(event) => onChange({ followUp: event.target.value })} required={followUpRequired} />
          </Field>
          {forDeal ? (
            <Field label="Deal's next step">
              <Input value={draft.nextStep} onChange={(event) => onChange({ nextStep: event.target.value })} placeholder="What happens next on the deal" />
            </Field>
          ) : null}
        </div>
      ) : null}

      <div>
        <Field label="Notes">
          <Textarea
            rows={4}
            value={draft.notes}
            onChange={(event) => onChange({ notes: event.target.value })}
            placeholder="What came up: objections, signals, next steps…"
          />
        </Field>
        <div className="mt-1.5 flex flex-wrap gap-1.5">
          {options?.note_chips.map((chip) => (
            <button
              key={chip.value}
              type="button"
              onClick={() => addChip(chip.label)}
              className="inline-flex h-6 items-center gap-1 rounded-full border border-line px-2 text-xs text-fg-muted hover:border-fg-subtle hover:text-fg"
            >
              <Plus aria-hidden className="size-3" /> {chip.label}
            </button>
          ))}
        </div>
      </div>
    </div>
  );
}
