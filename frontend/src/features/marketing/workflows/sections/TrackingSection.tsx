import type { PersonRef, WorkflowChannelDetail, WorkflowSection } from "@/shared/api/generated/model";
import type { Values } from "../FieldInput";
import type { PreflightRow } from "./PreflightTable";
import { SectionAiTracking } from "./SectionAiTracking";
import { SectionAudit } from "./SectionAudit";

/** The preflight rows the server sent for this section: all of them when a row names no section, else the rows that name it. */
export const preflightOf = (data: WorkflowChannelDetail, section: string): PreflightRow[] => ((data as WorkflowChannelDetail & { preflight?: PreflightRow[] }).preflight ?? []).filter((r) => !r.section || r.section === section);

/** Picks the section component for the two Phase 2 sections of the Audit and AI answers channel types. */
export function TrackingSection({ section, ...rest }: { section: WorkflowSection; values: Values; onChange: (key: string, v: unknown) => void; people: PersonRef[]; readOnly: boolean; preflight?: PreflightRow[] }) {
  return section.name === "Audit" ? <SectionAudit section={section} {...rest} /> : <SectionAiTracking section={section} {...rest} />;
}
