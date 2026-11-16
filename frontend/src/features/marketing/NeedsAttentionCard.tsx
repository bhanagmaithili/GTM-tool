import { AlertTriangle } from "lucide-react";
import { Link } from "react-router-dom";

import { useMarketingAttention } from "@/shared/api/generated/marketing-control-panel/marketing-control-panel";
import type { NeedsAttentionItem } from "@/shared/api/generated/model";
import { formatNumber } from "@/shared/lib/format";
import { Card, Skeleton, Tag } from "@/shared/ui";

const MINUTE = 60_000;

const age = (item: NeedsAttentionItem) => (item.days === 0 ? "today" : `${formatNumber(item.days)} ${item.days === 1 ? "day" : "days"}`);

/** An overdue item opens its Control panel motion (when the viewer can open the panel); an approval, and any item without a motion, opens its task. */
const linkOf = (item: NeedsAttentionItem, panel: boolean) =>
  item.reason === "overdue" && panel && item.motion_key ? `/marketing/control/${item.motion_key}` : `/marketing/my-day?tab=my_day&task=${item.task_id}`;

/** Read-only: the marketing head's and admins' list of Control panel items past their due date and approvals waiting more than two days. Renders only for them (the page decides). */
export function NeedsAttentionCard() {
  const { data, isLoading, error } = useMarketingAttention({ query: { staleTime: MINUTE } });
  if (error) return null; // not theirs to see, or not loadable: the page stays as it was
  return (
    <Card>
      <h2 className="flex items-center gap-2 border-b border-line-subtle px-4 py-2.5 text-sm font-medium">
        <AlertTriangle className="size-4 text-fg-muted" aria-hidden />
        Needs your attention
        {data ? <span className="rounded-full bg-surface-raised px-2 text-xs tabular-nums text-fg-muted" aria-label={`${data.count} items`}>{formatNumber(data.count)}</span> : null}
      </h2>
      {isLoading ? (
        <Skeleton className="m-4 h-16" />
      ) : data?.items.length ? (
        <ul className="divide-y divide-line-subtle">
          {data.items.map((item) => (
            <li key={`${item.reason}-${item.task_id}`}>
              <Link to={linkOf(item, data.control_panel)} className="flex flex-col gap-1 px-4 py-2.5 text-sm hover:bg-surface-raised sm:flex-row sm:items-center sm:gap-3">
                <span className="min-w-0 sm:flex-1">
                  <span className="block font-medium">{item.title}</span>
                  <span className="block text-xs text-fg-muted">
                    {[item.owner ? `Owner ${item.owner.name}` : null, item.reason === "approval" && item.approver ? `Approver ${item.approver.name}` : null, item.motion_name].filter(Boolean).join(" · ")}
                  </span>
                </span>
                <span className="flex flex-wrap items-center gap-x-3 gap-y-1">
                  <Tag color={item.reason === "overdue" ? "red" : "amber"}>{item.reason_label}</Tag>
                  <span className="text-xs tabular-nums text-fg-muted">{item.reason === "overdue" ? `Overdue ${age(item)}` : `Waiting ${age(item)}`}</span>
                </span>
              </Link>
            </li>
          ))}
        </ul>
      ) : (
        <p className="px-4 py-3 text-sm text-fg-muted">Nothing is overdue and no approval has waited more than two days.</p>
      )}
    </Card>
  );
}
