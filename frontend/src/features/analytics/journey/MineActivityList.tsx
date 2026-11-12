import { X } from "lucide-react";

import { useGetAnalyticsMineActivity } from "@/shared/api/generated/analytics/analytics";
import type { GetAnalyticsMineActivityKind } from "@/shared/api/generated/model";
import { formatNumber, formatStoredTime } from "@/shared/lib/format";
import { Button, Card, CardBody, CardHeader, EmptyState, ErrorState, Skeleton, Tag } from "@/shared/ui";
import { scopeLabel, v2Params, type AnalyticsScope } from "../useAnalyticsScope";

const KIND_LABEL: Record<GetAnalyticsMineActivityKind, string> = { calls: "Calls", emails: "Emails" };

/** Exactly the calls or emails a My numbers tile counts: the list is the pass that counted them, so its total is the tile's number. */
export function MineActivityList({ kind, scope, onClose }: { kind: GetAnalyticsMineActivityKind; scope: AnalyticsScope; onClose: () => void }) {
  const { data, isLoading, isError } = useGetAnalyticsMineActivity({ kind, ...v2Params(scope) });
  const heading = `${KIND_LABEL[kind]} · ${scopeLabel(scope)}`;
  const shown = data?.items.length ?? 0;
  return (
    <Card data-tour="analytics-mine-list">
      <CardHeader
        title={data ? `${heading}: ${formatNumber(data.total)}` : heading}
        actions={
          <Button size="sm" variant="ghost" onClick={onClose}>
            <X /> Close
          </Button>
        }
      />
      <CardBody className="flex flex-col gap-2">
        {isLoading ? <Skeleton className="h-24 w-full" /> : null}
        {isError ? <ErrorState title="Couldn't load this list" description="Try again in a moment." /> : null}
        {data && data.total === 0 ? <EmptyState title="Nothing counted" description="No activity is counted here for this period." /> : null}
        {data && data.total > 0 ? (
          <>
            <ul className="divide-y divide-line">
              {data.items.map((item, i) => (
                <li key={`${item.at}-${i}`} className="grid grid-cols-[7.5rem_5.5rem_1fr] items-start gap-x-3 gap-y-0.5 py-2 text-sm">
                  <span className="text-xs text-fg-muted tabular-nums">{formatStoredTime(item.at) ?? item.at}</span>
                  <Tag color={item.channel === "call" ? "green" : "blue"}>{item.channel === "call" ? "Call" : "Email"}</Tag>
                  <div className="min-w-0">
                    <div className="truncate text-fg">{[item.person, item.account].filter(Boolean).join(" · ") || "No person or account on file"}</div>
                    {item.subject ? <div className="truncate text-xs text-fg-muted">{item.subject}</div> : null}
                    {item.outcome ? <div className="text-xs text-fg-subtle">{item.outcome.replace(/_/g, " ")}</div> : null}
                  </div>
                </li>
              ))}
            </ul>
            {data.total > shown ? <p className="text-xs text-fg-subtle">{`Showing the latest ${formatNumber(shown)} of ${formatNumber(data.total)}.`}</p> : null}
          </>
        ) : null}
      </CardBody>
    </Card>
  );
}
