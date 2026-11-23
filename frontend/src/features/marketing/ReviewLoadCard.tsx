import { ChevronLeft, ChevronRight } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";

import { useGetReviewLoad } from "@/shared/api/generated/content/content";
import type { ReviewLoadRow } from "@/shared/api/generated/model";
import { formatDate, formatNumber } from "@/shared/lib/format";
import { Button, Card, Skeleton } from "@/shared/ui";
import { rowLabel, weekDay } from "./reviewLoad";

const MINUTE = 60_000;

/** A channel's rows open the sequences on that channel (the Sequences page filters on ?channel=). */
const sequencesLink = (row: ReviewLoadRow) => (row.channel ? `/marketing/sequences?channel=${encodeURIComponent(row.channel)}` : "/marketing/sequences");

/** Read-only: pieces due for review this week by channel (expected runs from the channel's target), the ones already in review and the ones waiting for the signed-in person. Always shown: an empty week says so, a failed load shows one plain line. */
export function ReviewLoadCard() {
  const [offset, setOffset] = useState(0);
  const { data, isLoading, error } = useGetReviewLoad({ week: weekDay(offset) }, { query: { staleTime: MINUTE } });
  const rows = data?.rows ?? [];
  return (
    <Card>
      <div className="flex items-center gap-2 border-b border-line-subtle px-4 py-2.5">
        <h2 className="min-w-0 flex-1 text-sm font-medium">
          Review load, {offset === 0 ? "this week" : data ? `${formatDate(data.week_start)} to ${formatDate(data.week_end)}` : "that week"}
          {offset === 0 && data ? <span className="ml-2 text-xs font-normal text-fg-muted">{formatDate(data.week_start)} to {formatDate(data.week_end)}</span> : null}
        </h2>
        <Button size="sm" variant="ghost" aria-label="Previous week" onClick={() => setOffset((n) => n - 1)}>
          <ChevronLeft />
        </Button>
        <Button size="sm" variant="ghost" aria-label="Next week" onClick={() => setOffset((n) => n + 1)}>
          <ChevronRight />
        </Button>
      </div>
      {error ? (
        <p className="px-4 py-3 text-sm text-fg-muted">Review load could not be loaded.</p>
      ) : isLoading ? (
        <Skeleton className="m-4 h-16" />
      ) : rows.length ? (
        <table className="w-full text-sm">
          <thead>
            <tr className="text-left text-xs text-fg-muted">
              <th className="px-4 py-2 font-normal">Channel</th>
              <th className="px-2 py-2 text-right font-normal">Due this week</th>
              <th className="px-2 py-2 text-right font-normal">In review</th>
              <th className="px-4 py-2 text-right font-normal">Waiting for you</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-line-subtle">
            {rows.map((row) => (
              <tr key={`${row.program ?? ""}|${row.channel ?? ""}`}>
                <td className="px-4 py-2">
                  <Link to={sequencesLink(row)} className="font-medium hover:underline focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none">
                    {rowLabel(row)}
                  </Link>
                </td>
                <td className="px-2 py-2 text-right tabular-nums">{formatNumber(row.expected_runs)}</td>
                <td className="px-2 py-2 text-right tabular-nums">
                  <Link to="/marketing/pieces?tab=review" className="hover:underline">{formatNumber(row.in_review)}</Link>
                </td>
                <td className="px-4 py-2 text-right tabular-nums">{formatNumber(row.in_review_mine)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : (
        <p className="px-4 py-3 text-sm text-fg-muted">Nothing expected or waiting this week.</p>
      )}
      <p className="border-t border-line-subtle px-4 py-2 text-xs text-fg-muted">Due this week comes from each channel's Target output, or the sequence's own rhythm when there is none. In review counts today's pieces, whatever the week.</p>
    </Card>
  );
}
