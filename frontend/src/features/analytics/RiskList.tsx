import { ShieldAlert } from "lucide-react";
import type { ReactNode } from "react";
import { Link } from "react-router-dom";

import type { RiskDeal, Risks } from "@/shared/api/generated/model";
import { cn } from "@/shared/lib/cn";
import { formatNumber } from "@/shared/lib/format";
import { money } from "@/shared/lib/money";
import { Card, CardHeader, EmptyState, Skeleton, Tag, Tooltip, type TagColor } from "@/shared/ui";
import { compactMoney } from "./charts/delta";
import { stageLabel, tidyCaps } from "./labels";

const COLORS: Record<string, TagColor> = { unanswered: "orange", stuck: "amber", overdue: "red", no_close_date: "gray", no_next_meeting: "red", quiet: "blue", pushed: "purple" };

function Row({ deal }: { deal: RiskDeal }) {
  return (
    <li className="flex flex-wrap items-start gap-x-4 gap-y-1.5 px-4 py-2.5 text-sm">
      <div className="min-w-0 flex-1 basis-56">
        <Link to={`/deals/${deal.id}`} className="font-medium text-fg hover:underline">
          {deal.name}
        </Link>
        <p className="truncate text-xs text-fg-muted">
          {[stageLabel(deal.stage_label), deal.owner?.name ? `AE ${deal.owner.name}` : "No AE", deal.sdr?.name ? `SDR ${deal.sdr.name}` : ""].filter(Boolean).join(" · ")}
        </p>
      </div>
      <div className="flex flex-1 basis-64 flex-wrap gap-1">
        {deal.reasons.map((reason) => (
          <Tag key={reason.code} color={COLORS[reason.code] ?? "gray"}>
            {tidyCaps(reason.label)}
          </Tag>
        ))}
      </div>
      <span className="w-20 shrink-0 text-right font-medium text-fg tabular-nums">{deal.value ? money(deal.value, deal.currency) : "—"}</span>
    </li>
  );
}

interface Props {
  risks: Risks | undefined;
  /** Show only the first few (Overview); the full list lives on Pipeline. */
  limit?: number;
  reason?: string;
  onReason?: (code: string) => void;
  footer?: ReactNode;
}

/** Open deals that need a manager, biggest first, each with the rule that flagged it. */
export function RiskList({ risks, limit, reason = "", onReason, footer }: Props) {
  const deals = (risks?.deals ?? []).filter((deal) => !reason || deal.reasons.some((r) => r.code === reason));
  const shown = limit ? deals.slice(0, limit) : deals;
  return (
    <Card className="min-w-0">
      <CardHeader
        className="h-auto min-h-10 flex-wrap gap-y-1.5 py-1.5"
        title={
          <Tooltip content="Open deals flagged by a rule: the client is waiting on our reply, past the stage's limit (business days, from Settings), date of meeting passed or missing, no touch from our side in two weeks, or the date pushed twice.">
            <span className="inline-flex items-center gap-2">
              <ShieldAlert aria-hidden className="size-4 text-fg-muted" /> Deals at risk
              {risks ? <span className="text-xs font-normal text-fg-muted">{`${formatNumber(risks.deals.length)} of ${formatNumber(risks.open_deals)} open`}</span> : null}
            </span>
          </Tooltip>
        }
      />
      {onReason && risks ? (
        <div className="flex flex-wrap gap-1.5 border-b border-line-subtle px-4 py-2">
          {[{ code: "", label: "Any reason", deals: risks.deals.length, value: 0 }, ...risks.counts].map((count) => (
            <button
              key={count.code || "all"}
              type="button"
              aria-pressed={reason === count.code}
              onClick={() => onReason(count.code)}
              className={cn(
                "inline-flex h-7 items-center gap-1.5 rounded-md px-2 text-sm transition-colors",
                reason === count.code ? "bg-ink text-ink-fg" : "text-fg-muted hover:bg-surface-overlay hover:text-fg",
              )}
            >
              {count.label}
              <span className="font-medium tabular-nums">{formatNumber(count.deals)}</span>
              {count.value ? <span className="text-xs opacity-70 tabular-nums">{compactMoney(count.value)}</span> : null}
            </button>
          ))}
        </div>
      ) : null}
      {!risks ? (
        <Skeleton className="m-4 h-32" />
      ) : shown.length ? (
        <ul className="divide-y divide-line-subtle">
          {shown.map((deal) => (
            <Row key={deal.id} deal={deal} />
          ))}
        </ul>
      ) : (
        <EmptyState title="Nothing at risk" description="No open deal trips a rule for these filters." />
      )}
      {footer ? <div className="border-t border-line-subtle px-4 py-2">{footer}</div> : null}
    </Card>
  );
}
