import { ArrowRight } from "lucide-react";
import { Link } from "react-router-dom";

import { useGetDeal, useGetDealOptions } from "@/shared/api/generated/deals/deals";
import { formatDay, humanize } from "@/shared/lib/format";
import { money } from "@/shared/lib/money";
import { Skeleton, Tag, type TagColor } from "@/shared/ui";
import { Block } from "./BriefSections";

/** Where the deal stands, and what this meeting has to find out (the MEDDPICC gaps, as questions). */
export function DealContext({ dealId }: { dealId: string }) {
  const deal = useGetDeal(dealId);
  const { data: options } = useGetDealOptions({ query: { staleTime: 5 * 60_000 } });
  if (deal.isLoading) return <Skeleton className="h-28" />;
  const d = deal.data;
  if (!d) return null;
  const stage = options?.stages.find((s) => s.id === d.stage);
  const hints = new Map((options?.meddpicc_dimensions ?? []).map((dimension) => [dimension.value, dimension.hint]));
  const gaps = d.meddpicc.dimensions.filter((dimension) => dimension.level <= 1);
  return (
    <Block
      title="The deal"
      action={
        <Link to={`/deals/${d.id}`} className="inline-flex items-center gap-1 text-xs text-accent hover:underline">
          Open the deal <ArrowRight className="size-3" />
        </Link>
      }
    >
      <div className="flex flex-col gap-2.5 rounded-lg border border-line p-3 text-sm">
        <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
          <span className="font-medium text-fg">{d.name}</span>
          <Tag color={(stage?.color as TagColor | undefined) ?? "gray"} dot>
            {stage?.label ?? humanize(d.stage)}
          </Tag>
          <span className="text-fg-muted tabular-nums">{money(d.value, d.currency)}</span>
          {d.owner ? <span className="text-fg-muted">AE {d.owner.name}</span> : null}
        </div>
        <p className="text-fg-muted">
          <span className="font-medium text-fg">Next step:</span> {d.next_step || "none set"}
          {d.next_step_due_at ? ` · due ${formatDay(d.next_step_due_at)}` : ""}
        </p>
        {gaps.length ? (
          <div>
            <p className="mb-1 font-medium text-fg">Find out in this meeting</p>
            <ul className="flex flex-col gap-1">
              {gaps.map((gap) => (
                <li key={gap.key} className="flex gap-2">
                  <Tag color={gap.level === 0 ? "red" : "amber"}>{gap.label}</Tag>
                  <span className="text-fg-muted">{hints.get(gap.key) ?? (gap.level === 0 ? "Not started" : "Identified, not yet validated")}</span>
                </li>
              ))}
            </ul>
          </div>
        ) : (
          <p className="text-fg-muted">Every MEDDPICC dimension is at least validated: use the meeting to confirm and move forward.</p>
        )}
      </div>
    </Block>
  );
}
