import { useState } from "react";

import type { SessionView } from "@/shared/api/generated/model";
import {
  useGetReviewSession,
  usePastReviews,
} from "@/shared/api/generated/sales-review/sales-review";
import { formatDay } from "@/shared/lib/format";
import { Dialog, Skeleton } from "@/shared/ui";
import { SessionBody } from "./ReviewSession";

/** Past reviews: date, title, items and how many are done; open one to add to it. */
export function PastReviews() {
  const past = usePastReviews();
  const [openId, setOpenId] = useState<string | null>(null);
  const [edited, setEdited] = useState<SessionView | null>(null);
  const loaded = useGetReviewSession(openId ?? "", {
    query: { enabled: !!openId },
  });
  const session =
    edited && edited.id === openId ? edited : (loaded.data ?? null);
  const rows = past.data ?? [];
  if (!rows.length) return null;
  return (
    <section
      aria-label="Past reviews"
      className="rounded-lg border border-line p-4"
    >
      <h2 className="mb-2 text-sm font-semibold text-fg">Past reviews</h2>
      <table className="w-full text-sm">
        <thead>
          <tr className="text-xs text-fg-muted">
            <th className="py-1 text-left font-medium">Date</th>
            <th className="py-1 text-left font-medium">Review</th>
            <th className="py-1 text-right font-medium">Items</th>
            <th className="py-1 text-right font-medium">Done</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.id} className="border-t border-line-subtle">
              <td className="py-1.5">{formatDay(row.taken_on)}</td>
              <td className="py-1.5">
                <button
                  type="button"
                  className="text-fg hover:underline"
                  onClick={() => {
                    setEdited(null);
                    setOpenId(row.id);
                  }}
                >
                  {row.title}
                </button>
              </td>
              <td className="py-1.5 text-right tabular-nums">{row.items}</td>
              <td className="py-1.5 text-right tabular-nums">
                {row.done} of {row.approved}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {openId ? (
        <Dialog
          open
          side="right"
          className="w-[min(40rem,100vw)]"
          onOpenChange={(next) => !next && setOpenId(null)}
          title="Past review"
          description="Reopen a review to add to it."
        >
          {session ? (
            <SessionBody session={session} onChange={setEdited} />
          ) : (
            <Skeleton className="h-32" />
          )}
        </Dialog>
      ) : null}
    </section>
  );
}
