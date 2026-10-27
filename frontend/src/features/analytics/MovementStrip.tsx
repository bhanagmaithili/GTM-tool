import { GitCompareArrows } from "lucide-react";

import type { Movement, MovementBucket } from "@/shared/api/generated/model";
import { cn } from "@/shared/lib/cn";
import { formatNumber } from "@/shared/lib/format";
import { Card, CardBody, CardHeader, Skeleton, Tooltip } from "@/shared/ui";
import { compactMoney } from "./charts/delta";

const TONE: Record<MovementBucket["key"], string> = {
  created: "text-fg",
  advanced: "text-fg",
  won: "text-success",
  lost: "text-danger",
  slipped: "text-warning",
  increased: "text-success",
  decreased: "text-danger",
};

function amount(bucket: MovementBucket): string {
  if (bucket.key === "increased" || bucket.key === "decreased") return `${bucket.value >= 0 ? "+" : "−"}${compactMoney(Math.abs(bucket.value))}`;
  return bucket.value ? compactMoney(bucket.value) : "";
}

/** What moved in the pipeline over the period: new, forward, won, lost, pushed, and amounts raised or cut. */
export function MovementStrip({ movement, onOpen }: { movement: Movement | undefined; onOpen: (bucket: MovementBucket) => void }) {
  return (
    <Card>
      <CardHeader
        title={
          <Tooltip content="Built from each deal's stage history and its logged close-date and amount edits.">
            <span className="inline-flex items-center gap-2">
              <GitCompareArrows aria-hidden className="size-4 text-fg-muted" /> What changed
            </span>
          </Tooltip>
        }
      />
      <CardBody className="grid grid-cols-2 gap-2 sm:grid-cols-4 xl:grid-cols-7">
        {movement
          ? movement.buckets.map((bucket) => (
              <Tooltip key={bucket.key} content={bucket.hint}>
                <button
                  type="button"
                  disabled={!bucket.deals}
                  onClick={() => onOpen(bucket)}
                  className="rounded-md px-2 py-1.5 text-left transition-colors hover:bg-surface-raised disabled:cursor-default disabled:hover:bg-transparent"
                >
                  <span className="block text-xs text-fg-muted">{bucket.label}</span>
                  <span className={cn("block text-lg font-semibold tracking-tight", bucket.deals ? TONE[bucket.key] : "text-fg-subtle")}>{formatNumber(bucket.deals)}</span>
                  <span className="block text-xs text-fg-muted tabular-nums">{amount(bucket)}</span>
                </button>
              </Tooltip>
            ))
          : Array.from({ length: 7 }, (_, index) => <Skeleton key={index} className="h-14" />)}
      </CardBody>
    </Card>
  );
}
