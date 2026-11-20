import { useGetAnalyticsMineActivity } from "@/shared/api/generated/analytics/analytics";
import type { GetAnalyticsMineActivityKind } from "@/shared/api/generated/model";
import { formatNumber } from "@/shared/lib/format";
import { Dialog } from "@/shared/ui";
import { ActivityRowsList, PAGE, useActivityQuery, type ActivityChannel } from "../ActivityRowsList";
import { scopeLabel, v2Params, type AnalyticsScope } from "../useAnalyticsScope";

export interface KindDrill {
  kind: GetAnalyticsMineActivityKind;
  repId: string;
  repName: string;
  title: string;
  connected?: boolean;
  tone?: "positive" | "negative";
}

const CHANNEL: Record<GetAnalyticsMineActivityKind, ActivityChannel> = {
  calls: "call", emails: "email", email_replies: "email", email_bounced: "email", linkedin_connects: "linkedin", linkedin_accepted: "linkedin", linkedin_messages: "linkedin",
};

/** The lines one Activity number counts: the list is the pass that counted them, so its total is the number the click came from. */
export function ActivityKindSheet({ drill, scope, onClose }: { drill: KindDrill; scope: AnalyticsScope; onClose: () => void }) {
  const controls = useActivityQuery();
  const { data, isLoading, isError } = useGetAnalyticsMineActivity({
    kind: drill.kind, user_id: drill.repId, ...(drill.connected ? { connected: true } : {}), ...(drill.tone ? { tone: drill.tone } : {}),
    ...v2Params(scope), q: controls.query.q || undefined, channel: controls.query.channel || undefined, offset: controls.query.offset, limit: PAGE,
  });
  const heading = `${drill.title} · ${drill.repName}${data ? `: ${formatNumber(data.all_total)}` : ""}`;
  return (
    <Dialog open side="right" className="w-[min(46rem,100vw)]" onOpenChange={(open) => !open && onClose()} title={heading} description={scopeLabel(scope)}>
      <ActivityRowsList data={data} isLoading={isLoading} isError={isError} controls={controls} channels={[CHANNEL[drill.kind]]} />
    </Dialog>
  );
}
