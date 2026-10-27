import { CalendarCheck } from "lucide-react";

import type { SalesDashboard } from "@/shared/api/legacyDashboard";
import { formatNumber } from "@/shared/lib/format";
import { Card, CardBody, CardHeader, Tooltip } from "@/shared/ui";
import { MEETING_BUCKETS, type MeetingBucket } from "./labels";

/** The demos booked in the period: how soon they happen, how senior, and how many moved. */
export function MeetingsBooked({ totals, onOpen }: { totals: SalesDashboard["meeting_bucket_totals"]; onOpen: (bucket: MeetingBucket, label: string) => void }) {
  return (
    <Card>
      <CardHeader
        title={
          <Tooltip content="Demos first scheduled in the period, grouped by their meeting date (as of today) and by who they're with. Each demo counts once.">
            <span className="inline-flex items-center gap-2">
              <CalendarCheck aria-hidden className="size-4 text-fg-muted" /> Meetings booked
            </span>
          </Tooltip>
        }
      />
      <CardBody className="grid grid-cols-2 gap-2 sm:grid-cols-5">
        {MEETING_BUCKETS.map((bucket) => (
          <Tooltip key={bucket.key} content={bucket.hint}>
            <button
              type="button"
              disabled={!totals[bucket.total]}
              onClick={() => onOpen(bucket.key, bucket.label)}
              className="rounded-md px-2 py-1.5 text-left transition-colors hover:bg-surface-raised disabled:cursor-default disabled:hover:bg-transparent"
            >
              <span className="block text-xs text-fg-muted">{bucket.label}</span>
              <span className="block text-lg font-semibold tracking-tight text-fg">{formatNumber(totals[bucket.total])}</span>
            </button>
          </Tooltip>
        ))}
      </CardBody>
    </Card>
  );
}
