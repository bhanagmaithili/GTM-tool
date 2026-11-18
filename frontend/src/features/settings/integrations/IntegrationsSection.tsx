import { meCan } from "@/shared/session/can";
import type { SectionProps } from "../sectionProps";
import { AgentStudioCard } from "./AgentStudioCard";
import { FramerSlotsCard } from "./FramerSlotsCard";
import { InboundKeysCard } from "./InboundKeysCard";
import { ReportSenderCard } from "./MailboxCards";
import { TldvCard, ZippyCalendarCard } from "./SyncCards";
import { ToolConnectionsCard } from "./ToolConnectionsCard";
import { TeamConnectionsCard } from "./TeamConnectionsCard";
import { WebsiteFormsCard } from "./WebsiteFormsCard";

/** The workspace's connections: the mailbox automatic email goes out from, the senders that post leads, and the tools the CRM pulls from. (Email comes in from each person's own mailbox: Settings → Connections.) */
export function IntegrationsSection({ me, canEdit }: SectionProps) {
  // "See team mailboxes" is its own permission; the server checks it too.
  const seesTeam = me.is_admin || me.capabilities.includes("view_team_mailboxes");
  return (
    <div className="flex flex-col gap-4">
      {seesTeam ? <TeamConnectionsCard /> : null}
      {me.is_admin && !me.view_only ? <AgentStudioCard /> : null}
      <InboundKeysCard canEdit={canEdit} />
      {me.is_admin && !me.view_only ? <WebsiteFormsCard /> : null}
      <ReportSenderCard canEdit={canEdit} />
      <TldvCard canEdit={canEdit} />
      <ZippyCalendarCard canEdit={canEdit} />
      {meCan(me, "marketing_admin") ? <ToolConnectionsCard /> : null}
      {me.is_admin && !me.view_only ? <FramerSlotsCard /> : null}
    </div>
  );
}
