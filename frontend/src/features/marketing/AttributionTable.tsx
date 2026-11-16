import { keepPreviousData } from "@tanstack/react-query";
import { Tags } from "lucide-react";
import { useState } from "react";

import { useGetMarketingAttribution } from "@/shared/api/generated/marketing/marketing";
import type { GetMarketingAttributionBy } from "@/shared/api/generated/model";
import { formatNumber } from "@/shared/lib/format";
import { Button, Card, CardHeader, EmptyState, ErrorState, Segmented, Skeleton } from "@/shared/ui";
import { duration } from "./format";

const GROUPS: { value: GetMarketingAttributionBy; label: string; column: string }[] = [
  { value: "source", label: "Source", column: "Source" },
  { value: "medium", label: "Medium", column: "Medium" },
  { value: "campaign", label: "Campaign", column: "Campaign" },
  { value: "content", label: "Content", column: "Content" },
  { value: "asset", label: "Asset", column: "Asset" },
];

export const NOT_TRACKED_NOTE = "Not tracked yet: senders add UTM fields";

/** Which UTM source, medium, campaign, content or marketing asset brings leads that turn into demos and wins; leads without it read Not tracked. */
export function AttributionTable({ days }: { days: number }) {
  const [by, setBy] = useState<GetMarketingAttributionBy>("source");
  const query = useGetMarketingAttribution({ days, by }, { query: { placeholderData: keepPreviousData } });
  const rows = query.data?.rows ?? [];
  const group = GROUPS.find((g) => g.value === by) ?? GROUPS[0];
  const tracked = rows.some((row) => row.value !== "");

  return (
    <Card className="min-w-0">
      <CardHeader
        title={
          <span className="inline-flex items-center gap-2">
            <Tags aria-hidden className="size-4 text-fg-muted" /> Lead attribution
          </span>
        }
        actions={<Segmented label="Group by" options={GROUPS.map(({ value, label }) => ({ value, label }))} value={by} onChange={setBy} />}
      />
      {query.isLoading ? (
        <Skeleton className="m-4 h-24" />
      ) : query.isError ? (
        <ErrorState title="Couldn't load lead attribution" action={<Button onClick={() => void query.refetch()}>Try again</Button>} />
      ) : !rows.length ? (
        <EmptyState title={NOT_TRACKED_NOTE} description="Pick a longer range, or add leads from a form, an event or an import." />
      ) : (
        <>
          {tracked ? null : <p className="border-b border-line-subtle px-4 py-2 text-xs text-fg-muted">{NOT_TRACKED_NOTE}</p>}
          <div className="overflow-x-auto">
            <table className="w-full min-w-[40rem] text-sm">
              <thead>
                <tr className="border-b border-line-subtle text-xs text-fg-muted">
                  <th className="px-4 py-2 text-left font-medium">{group.column}</th>
                  <th className="px-2 py-2 text-right font-medium">Leads</th>
                  <th className="px-2 py-2 text-right font-medium">Assigned</th>
                  <th className="px-2 py-2 text-right font-medium">Touched</th>
                  <th className="px-2 py-2 text-right font-medium">Demos</th>
                  <th className="px-2 py-2 text-right font-medium">Meetings</th>
                  <th className="px-2 py-2 text-right font-medium" title="From the lead arriving to the first call, email or LinkedIn touch: median, and 90 in 100 within">
                    Time to first touch
                  </th>
                  <th className="px-4 py-2 text-right font-medium">Won</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line-subtle">
                {rows.map((row) => (
                  <tr key={row.value || "not-tracked"} className={row.value ? undefined : "text-fg-muted"}>
                    <td className="max-w-56 truncate px-4 py-2 text-fg" title={row.label}>
                      {row.label}
                    </td>
                    <td className="px-2 py-2 text-right tabular-nums">{formatNumber(row.leads)}</td>
                    <td className="px-2 py-2 text-right tabular-nums">{formatNumber(row.assigned)}</td>
                    <td className="px-2 py-2 text-right tabular-nums">{formatNumber(row.first_touch)}</td>
                    <td className="px-2 py-2 text-right tabular-nums">{formatNumber(row.demos)}</td>
                    <td className="px-2 py-2 text-right tabular-nums">{formatNumber(row.meetings)}</td>
                    <td className="px-2 py-2 text-right whitespace-nowrap tabular-nums">
                      {row.ttft_median_hours == null ? "–" : `${duration(row.ttft_median_hours)} · p90 ${duration(row.ttft_p90_hours)}`}
                    </td>
                    <td className="px-4 py-2 text-right font-medium text-fg tabular-nums">{formatNumber(row.converted)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </Card>
  );
}
