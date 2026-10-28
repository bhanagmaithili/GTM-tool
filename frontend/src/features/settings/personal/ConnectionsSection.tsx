import type { SectionProps } from "../sectionProps";
import { EmailSection } from "./EmailSection";
import { NotificationsSection } from "./NotificationsSection";

/** Your connections in one place: the Gmail and calendar the CRM logs from, and the phone that Call rings. */
export function ConnectionsSection(props: SectionProps) {
  return (
    <div className="flex flex-col gap-4">
      <EmailSection {...props} />
      <NotificationsSection {...props} />
    </div>
  );
}
