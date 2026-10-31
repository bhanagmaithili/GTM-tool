import type { DealOptions } from "@/shared/api/generated/model";
import { Field, Input, Segmented, Select, Textarea } from "@/shared/ui";
import { VoiceCapture } from "@/features/sourcing/VoiceCapture";
import type { VoiceNote } from "@/features/sourcing/useVoiceNote";
import { COMPETITORS, DEAL_WON, LOST_TO_COMPETITOR, MIN_NOTE_CHARS, type CloseDraft, type KeepWatching, type StageAsks } from "./stageClose";

interface Props {
  asks: StageAsks;
  draft: CloseDraft;
  options: DealOptions | undefined;
  onChange: (changes: Partial<CloseDraft>) => void;
  voice: VoiceNote;
}

const WATCHING: { value: KeepWatching; label: string }[] = [
  { value: "yes", label: "Yes" },
  { value: "no", label: "No" },
  { value: "until", label: "Until a date" },
];

/** What a stage that needs a note asks: what happened, why, whether to keep watching it, and what would bring it back. */
export function StageNoteFields({ asks, draft, options, onChange, voice }: Props) {
  const typed = draft.note.trim().length;
  return (
    <>
      <Field label="What happened, and why is the deal moving?" hint={voice.note ? "We'll write out your recording and keep both." : typed < MIN_NOTE_CHARS ? `At least ${MIN_NOTE_CHARS} characters: ${typed} so far.` : undefined}>
        <Textarea data-tour="stage-note-text" rows={3} value={draft.note} disabled={Boolean(voice.note) || voice.recording} onChange={(event) => onChange({ note: event.target.value })} />
      </Field>
      <VoiceCapture voice={voice} />
      <Field label="Reason">
        <Select data-tour="stage-note-reason" value={draft.reason} onChange={(event) => onChange({ reason: event.target.value })}>
          <option value="">Pick a reason</option>
          {asks.offersDealWon ? <option value={DEAL_WON}>Deal won</option> : null}
          {options?.close_reasons.map((option) => (
            <option key={option.value} value={option.value}>
              {option.label}
            </option>
          ))}
        </Select>
      </Field>
      {draft.reason === LOST_TO_COMPETITOR ? (
        <Field label="Which competitor?">
          <Input list="stage-note-competitors" value={draft.competitor} maxLength={200} onChange={(event) => onChange({ competitor: event.target.value })} />
        </Field>
      ) : null}
      <datalist id="stage-note-competitors">
        {COMPETITORS.map((name) => (
          <option key={name} value={name} />
        ))}
      </datalist>
      {draft.doNotTarget ? null : (
        <div className="flex flex-col gap-1.5" data-tour="stage-keep-watching">
          <span className="text-sm font-medium text-fg">Keep watching for intent?</span>
          <Segmented label="Keep watching for intent" options={WATCHING} value={draft.keepWatching as KeepWatching} onChange={(keepWatching) => onChange({ keepWatching })} />
          {draft.keepWatching === "no" ? <span className="text-xs text-fg-muted">Intent tracking stops until someone turns it back on from the deal's History tab.</span> : null}
          {draft.keepWatching === "until" ? <Input type="date" aria-label="Stop watching after" value={draft.watchUntil} onChange={(event) => onChange({ watchUntil: event.target.value })} className="w-44" /> : null}
        </div>
      )}
      <Field label="What would make it worth re-engaging? (optional)">
        <Input value={draft.reengage} maxLength={2000} placeholder="New VP of PS, after their ERP migration in Q2, if they drop Rocketlane" onChange={(event) => onChange({ reengage: event.target.value })} />
      </Field>
    </>
  );
}
