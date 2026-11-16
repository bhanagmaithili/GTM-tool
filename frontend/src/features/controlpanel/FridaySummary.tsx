import { useControlFridaySummary } from "@/shared/api/generated/marketing-control-panel/marketing-control-panel";
import { Card, CardBody, CardHeader, Skeleton } from "@/shared/ui";
import { SummaryBody } from "./ReportBody";
import type { Period } from "./useUiState";

const ALL = ["verdict", "owners", "waiting", "escalations"];

/** Raghav's Friday review: every motion in one read, following the period switch. Read on the page; nothing is sent. */
export function FridaySummary({ period }: { period: Period }) {
  const q = useControlFridaySummary({ period });
  return (
    <Card>
      <CardHeader title={`Friday review${q.data ? `, ${q.data.period_label}` : ""}`} />
      <CardBody className="flex flex-col gap-4">
        {q.isPending ? <Skeleton className="h-16 w-full" /> : q.isError || !q.data ? <p className="text-sm text-fg-muted">Couldn't load the summary.</p> : q.data.motions.map((m) => (
          <div key={m.motion_key} className="border-b border-line-subtle pb-3 last:border-0">
            <h3 className="mb-1 text-sm font-medium">{m.motion_name}</h3>
            <SummaryBody s={m} show={ALL} />
          </div>
        ))}
      </CardBody>
    </Card>
  );
}
