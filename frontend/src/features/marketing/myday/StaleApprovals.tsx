import { Link } from "react-router-dom";

import { Card } from "@/shared/ui";
import type { MyDayStaleApproval } from "./types";

const DAY = 86_400_000;

/** Where a row opens: the piece in Review & send or the task sheet. */
export const staleTarget = (a: MyDayStaleApproval): string => (a.open_as === "piece" ? `/marketing/review-send?piece=${a.open_id}` : `/marketing/my-day?tab=my_day&task=${a.open_id}`);

const since = (iso: string, now = Date.now()) => {
  const days = Math.max(0, Math.floor((now - new Date(iso).getTime()) / DAY));
  return `${new Date(iso).toLocaleDateString(undefined, { day: "numeric", month: "short" })} (${days} ${days === 1 ? "day" : "days"})`;
};

/** Leaders only (the server sends the list to them alone): approvals waiting more than two days, longest first. The old "Needs your attention" approval rows now live here. */
export function StaleApprovals({ items }: { items: MyDayStaleApproval[] }) {
  return (
    <Card>
      <h2 className="border-b border-line-subtle px-4 py-2.5 text-sm font-medium">
        Approvals waiting more than 2 days <span className="tabular-nums text-fg-muted">{items.length}</span>
      </h2>
      {items.length ? (
        <ul className="divide-y divide-line-subtle">
          {items.map((a) => (
            <li key={a.key}>
              <Link to={staleTarget(a)} className="flex flex-col gap-1 px-4 py-2.5 text-sm hover:bg-surface-raised sm:flex-row sm:items-center sm:gap-3">
                <span className="min-w-0 font-medium sm:flex-1">{a.title}</span>
                <span className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-fg-muted">
                  <span>Waiting: {a.owner_name ?? "Nobody yet"}</span>
                  {a.approver_name ? <span>With: {a.approver_name}</span> : null}
                  <span className="tabular-nums">Since {since(a.waiting_since)}</span>
                </span>
              </Link>
            </li>
          ))}
        </ul>
      ) : (
        <p className="px-4 py-3 text-sm text-fg-muted">Nothing has waited more than 2 days.</p>
      )}
    </Card>
  );
}
