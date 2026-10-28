import type { SectionProps } from "../sectionProps";
import { InboundKeysCard } from "./InboundKeysCard";
import { ReportSenderCard } from "./MailboxCards";
import { ClickUpCard, TldvCard, ZippyCalendarCard } from "./SyncCards";

/** The workspace's connections: the mailbox automatic email goes out from, the senders that post leads, and the tools the CRM pulls from. (Email comes in from each person's own mailbox: Settings → Your Gmail.) */
export function IntegrationsSection({ canEdit }: SectionProps) {
  return (
    <div className="flex flex-col gap-4">
      <InboundKeysCard canEdit={canEdit} />
      <ReportSenderCard canEdit={canEdit} />
      <TldvCard canEdit={canEdit} />
      <ZippyCalendarCard canEdit={canEdit} />
      <ClickUpCard canEdit={canEdit} />
    </div>
  );
}
