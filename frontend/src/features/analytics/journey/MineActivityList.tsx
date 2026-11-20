import { X } from "lucide-react";

import { useGetAnalyticsMineActivity } from "@/shared/api/generated/analytics/analytics";
import type { GetAnalyticsMineActivityKind } from "@/shared/api/generated/model";
import { formatNumber } from "@/shared/lib/format";
import { Button, Card, CardBody, CardHeader } from "@/shared/ui";
import { ActivityRowsList, PAGE, useActivityQuery } from "../ActivityRowsList";
import { scopeLabel, v2Params, type AnalyticsScope } from "../useAnalyticsScope";

const KIND_LABEL: Record<GetAnalyticsMineActivityKind, string> = { calls: "Calls", emails: "Emails", email_replies: "Email replies", email_bounced: "Emails bounced", linkedin_connects: "LinkedIn connection requests", linkedin_accepted: "Accepted connection requests", linkedin_messages: "LinkedIn messages", linkedin_replies: "LinkedIn replies", responded: "Responded" };

/** Exactly the calls or emails a My numbers tile counts: the list is the pass that counted them, so its total is the tile's number. */
export function MineActivityList({ kind, scope, connected, onClose }: { kind: GetAnalyticsMineActivityKind; scope: AnalyticsScope; connected?: boolean; onClose: () => void }) {
  const controls = useActivityQuery();
  const { data, isLoading, isError } = useGetAnalyticsMineActivity({ kind, ...(connected ? { connected: true } : {}), ...v2Params(scope), q: controls.query.q || undefined, channel: controls.query.channel || undefined, offset: controls.query.offset, limit: PAGE });
  const heading = `${connected ? "Connected calls" : KIND_LABEL[kind]} · ${scopeLabel(scope)}`;
  return (
    <Card data-tour="analytics-mine-list">
      <CardHeader
        title={data ? `${heading}: ${formatNumber(data.all_total)}` : heading}
        actions={
          <Button size="sm" variant="ghost" onClick={onClose}>
            <X /> Close
          </Button>
        }
      />
      <CardBody>
        <ActivityRowsList data={data} isLoading={isLoading} isError={isError} controls={controls} channels={[kind === "calls" ? "call" : kind === "emails" ? "email" : "linkedin"]} />
      </CardBody>
    </Card>
  );
}
