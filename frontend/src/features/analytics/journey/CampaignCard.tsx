import { History, Send } from "lucide-react";

import type { Campaigns, OlderCampaign, SequenceRow } from "@/shared/api/generated/model";
import { formatNumber } from "@/shared/lib/format";
import { Badge, Card, CardHeader } from "@/shared/ui";
import { CardTitle } from "./CardTitle";
import { NumberTable, type Column } from "./NumberTable";
import { many, share } from "./share";

const SEQUENCES: Column<SequenceRow>[] = [
  { key: "active", label: "In it now", value: (r) => r.active },
  { key: "sent", label: "Sent", value: (r) => r.sent },
  { key: "replied", label: "Replied", value: (r) => r.replied },
  { key: "positive", label: "Positive", hint: "Replies marked positive.", value: (r) => r.positive },
  { key: "meetings", label: "Meetings", hint: "People whose campaign stopped because a meeting was booked.", value: (r) => r.meetings },
  { key: "accepted", label: "LinkedIn accepted", value: (r) => r.accepted },
  { key: "connected", label: "Calls connected", value: (r) => r.connected },
  { key: "bounced", label: "Bounced", value: (r) => r.bounced },
];

const OLDER: Column<OlderCampaign>[] = [
  { key: "sent", label: "Sent", value: (r) => r.sent },
  { key: "replied", label: "Replied", value: (r) => r.replied, sub: (r) => share(r.replied, r.sent, "") },
  { key: "bounced", label: "Bounced", value: (r) => r.bounced, sub: (r) => share(r.bounced, r.sent, ""), alert: (r) => r.sent > 0 && r.bounced / r.sent > 0.05 },
];

/** Campaigns on the spec's own measures, per sequence, with the old Instantly results for comparison. */
export function CampaignCard({ campaign }: { campaign: Campaigns }) {
  const waiting = campaign.by_rep.reduce((sum, row) => sum + row.waiting, 0);
  return (
    <>
      <Card data-tour="analytics-campaigns" className="min-w-0">
        <CardHeader
          className="h-auto min-h-10 flex-wrap gap-y-1 py-1.5"
          title={
            <CardTitle
              icon={<Send aria-hidden className="size-4 text-fg-muted" />}
              hint="Sent, replied, positive, meetings, LinkedIn accepted, calls connected and bounced, per sequence. There is no open or click tracking."
            >
              Campaigns
            </CardTitle>
          }
          actions={
            <span className="flex flex-wrap items-center gap-1.5">
              <Badge tone={waiting ? "warning" : "neutral"}>{many(waiting, "draft")} waiting for approval</Badge>
              <Badge tone={campaign.inboxes ? "neutral" : "danger"}>{many(campaign.inboxes, "sending inbox", "sending inboxes")}</Badge>
              <Badge tone="neutral">{many(campaign.manual_linkedin, "LinkedIn step")} by hand</Badge>
            </span>
          }
        />
        <NumberTable rows={campaign.sequences} columns={SEQUENCES} rowKey={(r) => r.name} first={{ label: "Sequence", value: (r) => r.name }} emptyText="No one is in a campaign" />
        {campaign.by_rep.length ? (
          <p className="border-t border-line-subtle px-4 py-2 text-xs text-fg-muted">
            Waiting for approval: {campaign.by_rep.map((row) => `${row.name.split(" ")[0]} ${formatNumber(row.waiting)}`).join(" · ")}
          </p>
        ) : null}
      </Card>
      <Card className="min-w-0">
        <CardHeader
          title={
            <CardTitle
              icon={<History aria-hidden className="size-4 text-fg-muted" />}
              hint="From the Instantly history the migration brought in, April to October. It stays here and on the timeline, and doesn't count in anyone's activity above."
            >
              Older Instantly campaigns
            </CardTitle>
          }
        />
        <NumberTable rows={campaign.older} columns={OLDER} rowKey={(r) => r.name} first={{ label: "Campaign", value: (r) => r.name }} emptyText="No older campaigns" />
      </Card>
    </>
  );
}
