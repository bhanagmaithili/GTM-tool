import type { DealOptions } from "@/shared/api/generated/model";
import { Field, Input, Select, Textarea } from "@/shared/ui";
import type { VoiceNote } from "@/features/sourcing/useVoiceNote";
import type { CloseDraft, StageAsks } from "./stageClose";
import { StageNoteFields } from "./StageNoteFields";

interface Props {
  asks: StageAsks;
  draft: CloseDraft;
  options: DealOptions | undefined;
  onChange: (changes: Partial<CloseDraft>) => void;
  voice: VoiceNote;
}

/** What leaving the pipeline asks: what happened and why, whether to target it again, and when to come back to it. */
export function StageCloseFields({ asks, draft, options, onChange, voice }: Props) {
  return (
    <>
      {asks.needsNote ? <StageNoteFields asks={asks} draft={draft} options={options} onChange={onChange} voice={voice} /> : null}
      {asks.asksReason && !asks.needsNote ? (
        <>
          <Field label={asks.needsReason ? "Reason" : "Reason (optional)"}>
            <Select value={draft.reason} onChange={(event) => onChange({ reason: event.target.value })}>
              <option value="">{asks.needsReason ? "Pick a reason" : "No reason"}</option>
              {options?.close_reasons.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Detail" hint="Powers the win/loss rollup.">
            <Textarea value={draft.detail} onChange={(event) => onChange({ detail: event.target.value })} placeholder="What happened, in a sentence" />
          </Field>
        </>
      ) : null}
      {asks.asksRevisit ? (
        <Field label={asks.needsRevisit ? "Revisit on" : "Revisit on (optional)"} hint="It can be researched and worked again from this day.">
          <Input type="date" value={draft.revisit} onChange={(event) => onChange({ revisit: event.target.value })} />
        </Field>
      ) : null}
      {asks.asksDoNotTarget ? (
        <div className="flex flex-col gap-2">
          <label className="flex items-center gap-2 text-sm text-fg">
            <input type="checkbox" className="size-3.5 accent-accent" checked={draft.doNotTarget} onChange={(event) => onChange({ doNotTarget: event.target.checked })} />
            Do not target this account again
          </label>
          {draft.doNotTarget ? (
            <Field label="Why not?">
              <Textarea rows={2} value={draft.doNotTargetReason} onChange={(event) => onChange({ doNotTargetReason: event.target.value })} placeholder="It stays out of research and intent tracking for good" />
            </Field>
          ) : null}
        </div>
      ) : null}
    </>
  );
}
