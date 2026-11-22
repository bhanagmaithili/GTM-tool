import type { PersonRef, WorkflowSection } from "@/shared/api/generated/model";
import type { Values } from "../FieldInput";
import { SectionFrame } from "../detail/SectionFrame";
import { PreflightTable, type PreflightRow } from "./PreflightTable";
import { SpecFieldGrid, type SpecField } from "./SpecFieldGrid";

/** AI-answers tracking: only what works. The prompts and answers live in BeaconTrack, so Prompts watched and Read every are read only; Engines the CRM has answers for are ticked, the others greyed with the reason; Competitors tracked and A gap is decide what counts as a gap. Below, what the monitor is sent (the preflight). */
export function SectionAiTracking({ section, values, onChange, people, readOnly, preflight = [] }: { section: WorkflowSection; values: Values; onChange: (key: string, v: unknown) => void; people: PersonRef[]; readOnly: boolean; preflight?: PreflightRow[] }) {
  return (
    <SectionFrame title={section.name} muted={readOnly} note="The prompts and answers live in BeaconTrack. This channel reads them; nothing is typed twice.">
      <SpecFieldGrid fields={(section.fields ?? []) as SpecField[]} values={values} onChange={onChange} people={people} readOnly={readOnly} />
      <PreflightTable title="Preflight: what the AI answers monitor is sent" rows={preflight} footnote="A dry run shows the exact list sent before the first real run. A run is refused, with the reason on this page, if any input is missing." />
    </SectionFrame>
  );
}
