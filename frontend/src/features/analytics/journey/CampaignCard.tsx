import { Send } from "lucide-react";
import { Link } from "react-router-dom";

import type { Campaigns } from "@/shared/api/generated/model";
import { formatNumber } from "@/shared/lib/format";
import { Badge, Card, CardHeader } from "@/shared/ui";
import { CardTitle } from "./CardTitle";
import { many } from "./share";

/** What waits on people, as a small strip. The campaigns themselves, with their numbers, are on the Campaigns tab. */
export function CampaignCard({ campaign }: { campaign: Campaigns }) {
  const waiting = campaign.by_rep.reduce((sum, row) => sum + row.waiting, 0);
  return (
    <Card data-tour="analytics-campaigns" className="min-w-0">
      <CardHeader
        className="h-auto min-h-10 flex-wrap gap-y-1 py-1.5"
        title={
          <CardTitle icon={<Send aria-hidden className="size-4 text-fg-muted" />} hint="What is waiting on people in the campaigns. The numbers for each campaign are on the Campaigns tab.">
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
      {campaign.by_rep.length ? (
        <p className="border-t border-line-subtle px-4 py-2 text-xs text-fg-muted">
          Waiting for approval: {campaign.by_rep.map((row) => `${row.name.split(" ")[0]} ${formatNumber(row.waiting)}`).join(" · ")}
        </p>
      ) : null}
      <p className="border-t border-line-subtle px-4 py-2 text-sm">
        <Link to="/sales-analytics/campaigns" className="text-fg underline">
          See the campaigns, with their replies and meetings
        </Link>
      </p>
    </Card>
  );
}
