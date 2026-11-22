import { Field, Input, Textarea } from "@/shared/ui";
import type { SlotBrief } from "./planApi";

/** A comparison page needs the rival and real research about them before the agent can draft, and a slot has no piece yet: they are typed here, in the slot's brief. Public facts only, one block per source. */
export function CompetitorFields({ brief, onChange }: { brief: SlotBrief; onChange: (patch: Partial<SlotBrief>) => void }) {
  return (
    <>
      <Field label="Competitor" hint="The rival this comparison page is about.">
        <Input aria-label="Competitor" maxLength={200} value={brief.competitor ?? ""} onChange={(e) => onChange({ competitor: e.target.value || null })} />
      </Field>
      <Field label="Research notes about the competitor" hint="Public, recent facts about them: links and key facts, one block per source, a blank line between blocks.">
        <Textarea aria-label="Research notes about the competitor" rows={6} maxLength={20000} value={brief.competitor_notes ?? ""} onChange={(e) => onChange({ competitor_notes: e.target.value || null })} />
      </Field>
    </>
  );
}
