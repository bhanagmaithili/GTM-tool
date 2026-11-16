import { ShieldCheck } from "lucide-react";

import { useAssurance } from "@/shared/api/generated/marketing-control-panel/marketing-control-panel";
import type { AssuranceRow } from "@/shared/api/generated/model";
import { formatDateTime } from "@/shared/lib/format";
import { Card, CardBody, CardHeader, EmptyState, Skeleton, Tag } from "@/shared/ui";

const trendText = (n: number) => (n === 0 ? "no change" : n < 0 ? `${-n} fewer` : `${n} more`);

function Row({ r }: { r: AssuranceRow }) {
  const problem = r.late ? "Did not run on schedule" : r.failed_in_a_row >= 2 ? `Failed ${r.failed_in_a_row} times in a row` : r.last_status === "failed" ? "Last run failed" : null;
  return (
    <tr className="border-t border-line-subtle align-top">
      <td className="py-2 pr-3"><span className="font-medium">{r.name}</span><span className="block text-xs text-fg-muted">{[r.schedule.replace("_", " "), r.owner_name].filter(Boolean).join(", ")}</span></td>
      <td className="py-2 pr-3 text-xs">{r.last_run_at ? formatDateTime(r.last_run_at) : "Never"}{problem ? <Tag color="red" className="ml-1">{problem}</Tag> : null}</td>
      <td className="py-2 pr-3 tabular-nums">{r.new}</td>
      <td className="py-2 pr-3 tabular-nums">{r.open}</td>
      <td className="py-2 pr-3 tabular-nums">{r.fixed}</td>
      <td className="py-2 pr-3 text-xs tabular-nums">{r.high} high, {r.medium} medium, {r.low} low</td>
      <td className="py-2 text-xs">{trendText(r.trend)}</td>
    </tr>
  );
}

/** The weekly assurance report (X-10): every audit that ran, when, what it found this week, what is still open and how that moved since last week. Admins only (the server refuses everyone else, then no card). */
export function AssuranceReport() {
  const query = useAssurance(undefined, { query: { retry: false } });
  if (query.isError) return null;
  const rows = query.data?.rows ?? [];
  return (
    <Card>
      <CardHeader title={<span className="inline-flex items-center gap-2"><ShieldCheck aria-hidden className="size-4 text-fg-muted" /> Assurance, this week</span>} />
      <CardBody>
        {query.isPending ? <Skeleton className="h-16 w-full" /> : rows.length === 0 ? (
          <EmptyState title="No audit has run yet" description="Audits are off until an admin switches them on. When they run, this shows what each found and how it moved." />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[40rem] text-left text-sm">
              <thead className="text-xs text-fg-muted"><tr><th className="pb-1 pr-3 font-normal">Check</th><th className="pb-1 pr-3 font-normal">Last run</th><th className="pb-1 pr-3 font-normal">New</th><th className="pb-1 pr-3 font-normal">Open</th><th className="pb-1 pr-3 font-normal">Fixed</th><th className="pb-1 pr-3 font-normal">Open by severity</th><th className="pb-1 font-normal">Since last week</th></tr></thead>
              <tbody>{rows.map((r) => <Row key={r.key} r={r} />)}</tbody>
            </table>
          </div>
        )}
      </CardBody>
    </Card>
  );
}
