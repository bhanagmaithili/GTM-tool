import type { PersonRef, WorkflowSection } from "@/shared/api/generated/model";
import type { Values } from "../FieldInput";
import { SectionFrame } from "../detail/SectionFrame";
import { PreflightTable, type PreflightRow } from "./PreflightTable";
import { SpecFieldGrid, type SpecField } from "./SpecFieldGrid";

/** Audit: only settings that work. The Search Console property comes from Connections and is read only; Run (Weekly on Monday or Monthly), Show findings at least, and the Fix owner are the person's. Below, what the audit is sent (the preflight): each input, where the CRM gets it, and whether it is ready. */
export function SectionAudit({ section, values, onChange, people, readOnly, preflight = [] }: { section: WorkflowSection; values: Values; onChange: (key: string, v: unknown) => void; people: PersonRef[]; readOnly: boolean; preflight?: PreflightRow[] }) {
  return (
    <SectionFrame title={section.name} muted={readOnly} note="Only settings that work are shown. Re-check is not a setting: it is the next scheduled run.">
      <SpecFieldGrid fields={(section.fields ?? []) as SpecField[]} values={values} onChange={onChange} people={people} readOnly={readOnly} />
      <PreflightTable title="Preflight: what the audit is sent" rows={preflight} footnote="A dry run shows the exact list sent before the first real run. A run is refused, with the reason on this page, if any input is missing." />
    </SectionFrame>
  );
}
