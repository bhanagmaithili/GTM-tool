import { Card, EmptyState, ErrorState, Skeleton } from "@/shared/ui";
import { byOverdue, useMyDayTab } from "./teamTypes";

/** Leaders only: each person's open, overdue and waiting-for-approval counts, most overdue first. */
export function TeamTable() {
  const query = useMyDayTab("team");
  if (query.error) return <ErrorState title="Couldn't load the team" />;
  if (query.isLoading) return <Skeleton className="h-24" />;
  const rows = byOverdue(query.data?.team ?? []);
  if (!rows.length) return <EmptyState title="No one on the team yet" description="People with open work show here." />;
  return (
    <Card>
      <table className="w-full text-sm">
        <thead>
          <tr className="border-b border-line-subtle text-left text-xs text-fg-muted">
            <th className="px-4 py-2 font-medium">Name</th>
            <th className="px-4 py-2 text-right font-medium">Open</th>
            <th className="px-4 py-2 text-right font-medium">Overdue</th>
            <th className="px-4 py-2 text-right font-medium">Waiting approval</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-line-subtle">
          {rows.map((row) => (
            <tr key={row.user_id}>
              <td className="px-4 py-2 font-medium">{row.name}</td>
              <td className="px-4 py-2 text-right tabular-nums">{row.open}</td>
              <td className={`px-4 py-2 text-right tabular-nums ${row.overdue ? "font-medium text-danger" : ""}`}>{row.overdue}</td>
              <td className="px-4 py-2 text-right tabular-nums">{row.waiting_approval}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </Card>
  );
}
