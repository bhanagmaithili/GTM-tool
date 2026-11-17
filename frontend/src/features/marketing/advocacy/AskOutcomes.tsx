import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { apiFetch } from "@/shared/api/http";
import { datedFilename, downloadCsv } from "@/shared/lib/csv";
import { Button, toast } from "@/shared/ui";

const BASE = "/api/v2/advocacy/review-asks/outcomes";

interface Counts {
  asked: number;
  answered: number;
  agreed: number;
  published: number;
  declined: number;
  no_response: number;
  still_open: number;
}
export interface OutcomeReport {
  since: string;
  until: string;
  totals: Counts;
  months: (Counts & { month: string })[];
  clients: (Counts & { account: { id: string; name: string }; last_asked_on: string })[];
}

const COLUMNS: [keyof Counts, string][] = [
  ["asked", "Asked"],
  ["answered", "Answered"],
  ["agreed", "Agreed"],
  ["published", "Published"],
  ["declined", "Declined"],
  ["no_response", "No response"],
  ["still_open", "Still open"],
];
const monthName = (iso: string) => new Date(`${iso}T00:00:00Z`).toLocaleDateString(undefined, { month: "short", year: "numeric", timeZone: "UTC" });

/** What happened to the review asks: sent, answered, agreed and published, per month and per client (the last six months), with a CSV for the sheet. Read-only. */
export function AskOutcomes() {
  const [busy, setBusy] = useState(false);
  const report = useQuery({ queryKey: ["review-ask-outcomes"], queryFn: () => apiFetch<OutcomeReport>(BASE, { method: "GET" }), staleTime: 60_000 });
  const data = report.data;

  const download = async () => {
    setBusy(true);
    try {
      const text = await apiFetch<string>(`${BASE}/export`, { method: "GET" });
      await downloadCsv(datedFilename("review-ask-outcomes"), text.replace(/^\uFEFF/, ""));
    } catch {
      toast.error("The outcomes weren't exported");
    } finally {
      setBusy(false);
    }
  };

  if (!data || data.totals.asked === 0) {
    return (
      <section aria-label="Ask outcomes" className="border-t border-line-subtle">
        <h3 className="px-4 pt-3 text-sm font-medium">Outcomes</h3>
        <p className="px-4 py-3 text-sm text-fg-muted">{data ? "No review asks in the last six months." : "Loading outcomes…"}</p>
      </section>
    );
  }
  return (
    <section aria-label="Ask outcomes" className="border-t border-line-subtle pb-2">
      <div className="flex flex-wrap items-center justify-between gap-2 px-4 pt-3">
        <h3 className="text-sm font-medium">Outcomes, last six months</h3>
        <Button size="sm" variant="secondary" disabled={busy} onClick={() => void download()}>
          Download CSV
        </Button>
      </div>
      <div className="overflow-x-auto px-4 py-2">
        <table className="w-full min-w-[34rem] text-sm">
          <thead>
            <tr className="text-left text-fg-muted">
              <th className="py-1 pr-3 font-normal">Month</th>
              {COLUMNS.map(([, label]) => (
                <th key={label} className="px-2 py-1 text-right font-normal">
                  {label}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {data.months.map((m) => (
              <tr key={m.month} className="border-t border-line-subtle">
                <td className="py-1 pr-3">{monthName(m.month)}</td>
                {COLUMNS.map(([key]) => (
                  <td key={key} className="px-2 py-1 text-right tabular-nums">
                    {m[key]}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <h4 className="px-4 pt-1 text-sm font-medium">By client</h4>
      <div className="overflow-x-auto px-4 py-2">
        <table className="w-full min-w-[34rem] text-sm">
          <tbody>
            {data.clients.map((c) => (
              <tr key={c.account.id} className="border-t border-line-subtle">
                <td className="py-1 pr-3 font-medium">{c.account.name}</td>
                {COLUMNS.map(([key, label]) => (
                  <td key={key} className="px-2 py-1 text-right tabular-nums" title={label}>
                    {c[key]}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}
