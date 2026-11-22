import { Card } from "@/shared/ui";
import { day } from "./fmt";
import type { SiteAudit } from "./organicApi";

/** Search Console, this week: read from Connections, never changed from here. It tells the audit which pages matter most. */
export function SearchConsoleCard({ sc }: { sc: SiteAudit["search_console"] }) {
  return (
    <Card aria-label="Search Console" className="flex flex-col gap-3 p-4">
      <h2 className="text-base font-semibold">Search Console, this week</h2>
      {sc.property ? <p className="text-sm text-fg-muted">Read from Connections: {sc.property}{sc.last_read ? `, last read ${day(sc.last_read)}` : ""}. It tells the audit which pages matter most; it is never changed from here.</p> : <p className="text-sm text-fg-muted">Search Console is not connected, so pages are not ordered by weight. Connect it in Connections (admin).</p>}
      {sc.property ? (
        <table className="w-full text-left text-sm"><thead className="text-xs text-fg-muted"><tr><th className="py-2">Measure</th><th>Value</th></tr></thead>
          <tbody>
            <tr className="border-t border-line-subtle"><td className="py-2 pr-3">Clicks, impressions, click rate, position</td><td>{sc.weeks_stored === null ? "Not read yet" : `${sc.weeks_stored} weeks stored${sc.last_week ? `, to ${day(sc.last_week)}` : ""}`}</td></tr>
            {sc.unmatched_pages ? <tr className="border-t border-line-subtle"><td className="py-2 pr-3">Pages with no click data</td><td>{`${sc.unmatched_pages} unmatched pages`}</td></tr> : null}
          </tbody></table>
      ) : null}
    </Card>
  );
}
