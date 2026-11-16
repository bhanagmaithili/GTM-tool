import { Link } from "react-router-dom";

import { useGetReviewLoad } from "@/shared/api/generated/content/content";
import { Card } from "@/shared/ui";

/** Reviewers: the pieces the sequences will start this week, by channel, and what is waiting for review now. Shows nothing when there is neither. */
export function ReviewLoadCard() {
  const load = useGetReviewLoad(undefined, { query: { staleTime: 60_000 } }).data;
  const rows = load?.rows ?? [];
  if (!rows.length) return null;
  const expected = rows.filter((r) => r.expected_runs > 0);
  const waiting = rows.reduce((n, r) => n + r.in_review, 0);
  const mine = rows.reduce((n, r) => n + r.in_review_mine, 0);
  return (
    <Card>
      <div className="flex flex-col gap-1 p-4 text-sm">
        <h2 className="font-medium">Review load this week</h2>
        {expected.length ? <p className="text-fg-muted">Expected: {expected.map((r) => `${r.expected_runs} ${r.channel ?? r.program ?? "pieces"}`).join(", ")}.</p> : null}
        <p className="text-fg-muted">
          Waiting for review now: {waiting}
          {mine ? <> ({mine} for you, <Link to="/marketing/review-send" className="text-accent hover:underline">open Review &amp; send</Link>)</> : null}.
        </p>
      </div>
    </Card>
  );
}
