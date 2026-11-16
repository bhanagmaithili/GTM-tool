import { formatDay } from "@/shared/lib/format";
import { usePastChannelReviews } from "./api";

/** Reviews that have notes or action items, newest first. */
export function PastChannelReviews() {
  const past = usePastChannelReviews();
  const rows = past.data ?? [];
  if (!rows.length) return null;
  return (
    <section aria-label="Past reviews" className="rounded-lg border border-line p-4">
      <h2 className="mb-2 text-sm font-semibold text-fg">Past reviews</h2>
      <table className="w-full text-sm">
        <thead>
          <tr className="text-xs text-fg-muted">
            <th className="py-1 text-left font-medium">Starting</th>
            <th className="py-1 text-left font-medium">Review</th>
            <th className="py-1 text-right font-medium">Action items</th>
            <th className="py-1 text-right font-medium">Notes</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.session_id} className="border-t border-line">
              <td className="py-1">{formatDay(r.period_start)}</td>
              <td className="py-1">{r.period === "weekly" ? "Weekly" : "Monthly"}</td>
              <td className="py-1 text-right">{r.items}</td>
              <td className="py-1 text-right">{r.has_notes ? "Yes" : "None"}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}
