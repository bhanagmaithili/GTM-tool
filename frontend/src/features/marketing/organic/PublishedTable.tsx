import { Link } from "react-router-dom";

import { Card } from "@/shared/ui";
import { day } from "./fmt";
import type { Published } from "./organicApi";
import { NOT_CITED_4_WEEKS, NOT_TRACKED_YET } from "./words";

const WEEKS_4 = 28 * 24 * 3600 * 1000;

/** Answer pages we published: each live page, the question it answers, and whether it is cited since. A page linked to a gap and still not cited after 4 weeks says so in the mock's words. */
export function PublishedTable({ rows }: { rows: Published[] }) {
  const cited = (p: Published) => {
    if (p.cited_since) return day(p.cited_since);
    if (p.note) return p.note;
    if (p.tracked === false && p.gap_id) return NOT_TRACKED_YET; // the live address is missing: the API says so (tracked=false)
    return p.gap_id && p.published_on && Date.now() - new Date(p.published_on).getTime() >= WEEKS_4 ? NOT_CITED_4_WEEKS : "Not tracked yet";
  };
  return (
    <Card aria-label="Answers published" className="flex flex-col gap-3 p-4">
      <h2 className="text-base font-semibold">Answer pages we published</h2>
      <p className="text-sm text-fg-muted">Each live page and whether it is now cited. Filled from the Publish step and the weekly read.</p>
      {rows.length === 0 ? <p className="text-sm text-fg-muted">No answer pages published yet.</p> : (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[44rem] text-left text-sm">
            <thead className="text-xs text-fg-muted"><tr><th className="py-2 pr-3">Page</th><th className="pr-3">Published</th><th className="pr-3">Question it answers</th><th>Cited since</th></tr></thead>
            <tbody>{rows.map((p) => (
              <tr key={p.piece_id} className="border-t border-line-subtle align-top">
                <td className="py-2 pr-3 break-words"><Link className="text-brand underline" to={`/marketing/pieces/${p.piece_id}`}>{p.title}</Link></td><td className="whitespace-nowrap pr-3">{day(p.published_on)}</td><td className="pr-3">{p.question ?? (p.gap_id ? "" : "Not linked to a gap")}</td><td className="break-words">{cited(p)}</td>
              </tr>
            ))}</tbody>
          </table>
        </div>
      )}
    </Card>
  );
}
