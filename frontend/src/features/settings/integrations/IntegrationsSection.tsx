import type { SectionProps } from "../sectionProps";
import { InboundKeysCard } from "./InboundKeysCard";
import { ReportSenderCard, SharedInboxCard } from "./MailboxCards";
import { ClickUpCard, TldvCard, ZippyCalendarCard } from "./SyncCards";

/** The workspace's connections: the mailboxes email comes in and goes out through, the senders that post leads, and the tools the CRM pulls from. */
export function IntegrationsSection({ canEdit }: SectionProps) {
  return (
    <div className="flex flex-col gap-4">
      <SharedInboxCard canEdit={canEdit} />
      <InboundKeysCard canEdit={canEdit} />
      <ReportSenderCard canEdit={canEdit} />
      <TldvCard canEdit={canEdit} />
      <ZippyCalendarCard canEdit={canEdit} />
      <ClickUpCard canEdit={canEdit} />
    </div>
  );
}
