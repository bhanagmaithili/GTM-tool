import type { MeRead } from "@/shared/api/generated/model";

/** What every settings section gets from the page. */
export interface SectionProps {
  me: MeRead;
  /** The viewer may change this section (admin, or a role with the power it needs); otherwise it's read-only. */
  canEdit: boolean;
}
