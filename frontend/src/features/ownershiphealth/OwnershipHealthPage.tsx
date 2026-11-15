import { Download, ShieldCheck } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";

import { useGetOwnershipHealth } from "@/shared/api/generated/ownership-health/ownership-health";
import type { HealthRow } from "@/shared/api/generated/model";
import { Badge, Button, Card, CardBody, EmptyState, ErrorState, Select, Skeleton } from "@/shared/ui";

const CSV_HEAD = ["Side", "Account", "Issue", "AE", "SDR", "Deal", "Stage", "Deal owner", "Deal SDR", "Suggested fix", "Counted"];

function csv(rows: HealthRow[]): string {
  const cell = (value: string | null | undefined) => `"${(value ?? "").replace(/"/g, '""')}"`;
  const lines = rows.map((row) =>
    [row.side === "partner" ? "Partnerships" : "Sales", row.account_name, row.issue_label, row.ae_name, row.sdr_name, row.deal_name, row.stage, row.deal_owner_name, row.deal_sdr_name, row.suggested_fix, row.info ? "No (information)" : "Yes"].map(cell).join(","),
  );
  return [CSV_HEAD.map(cell).join(","), ...lines].join("\n");
}

function download(rows: HealthRow[]) {
  const url = URL.createObjectURL(new Blob([csv(rows)], { type: "text/csv" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = "ownership-health.csv";
  link.click();
  URL.revokeObjectURL(url);
}

/** Accounts that need an owner, an AE or an SDR, and deals whose owner differs from their account's. Read-only: fix it where it lives and the row goes. */
export default function OwnershipHealthPage() {
  const health = useGetOwnershipHealth();
  const [issue, setIssue] = useState("");
  const [side, setSide] = useState("");
  const data = health.data;
  const shown = (data?.rows ?? []).filter((row) => (!issue || row.issue === issue) && (!side || row.side === side));

  return (
    <section aria-label="Ownership health" className="flex flex-col gap-4 p-4 sm:p-6" data-tour="ownership-health">
      <header className="flex flex-wrap items-center justify-between gap-2">
        <h1 className="flex items-center gap-2 text-lg font-semibold text-fg">
          <ShieldCheck aria-hidden className="size-5 text-fg-muted" /> Ownership health
        </h1>
        <div className="flex flex-wrap items-center gap-2">
          <Select aria-label="Issue" value={issue} onChange={(event) => setIssue(event.target.value)} className="h-8 w-60">
            <option value="">Every issue</option>
            {Object.keys(data?.counts.by_issue ?? {}).map((key) => (
              <option key={key} value={key}>
                {data?.rows.find((row) => row.issue === key)?.issue_label ?? key}
              </option>
            ))}
          </Select>
          <Select aria-label="Side" value={side} onChange={(event) => setSide(event.target.value)} className="h-8 w-40">
            <option value="">Sales and Partnerships</option>
            <option value="sales">Sales</option>
            <option value="partner">Partnerships</option>
          </Select>
          <Button size="sm" variant="secondary" disabled={!shown.length} onClick={() => download(shown)} data-tour="ownership-download">
            <Download aria-hidden className="size-4" /> Download
          </Button>
        </div>
      </header>
      {health.isLoading ? (
        <Skeleton className="h-96" />
      ) : health.error || !data ? (
        <ErrorState title="Couldn't load the list" />
      ) : (
        <>
          <p className="text-sm text-fg-muted" data-tour="ownership-summary">
            {data.counts.accounts} accounts need an owner, an AE or an SDR, and {data.counts.deals} open deals differ from their account's owner. Nothing here is changed for you: assign the owner in the usual screen and the row is gone on the next look. The
            morning bell and task for the Head of Sales are {data.switch_on ? "on" : "off"}.
          </p>
          {shown.length ? (
            <Card>
              <CardBody className="overflow-x-auto p-0">
                <table className="w-full text-left text-sm">
                  <thead className="text-xs text-fg-muted">
                    <tr>
                      <th className="px-3 py-2">Account</th>
                      <th className="px-3 py-2">Issue</th>
                      <th className="px-3 py-2">AE</th>
                      <th className="px-3 py-2">SDR</th>
                      <th className="px-3 py-2">Deal</th>
                      <th className="px-3 py-2">Suggested fix</th>
                    </tr>
                  </thead>
                  <tbody>
                    {shown.map((row) => (
                      <tr key={`${row.account_id}-${row.side}-${row.issue}-${row.deal_id ?? ""}`} className="border-t border-border align-top">
                        <td className="px-3 py-2">
                          <Link className="text-accent hover:underline" to={row.link}>
                            {row.account_name}
                          </Link>
                          {row.side === "partner" ? <Badge className="ml-2">Partnerships</Badge> : null}
                        </td>
                        <td className="px-3 py-2">
                          {row.issue_label}
                          {row.info ? <span className="block text-xs text-fg-muted">Customer: for information, not counted</span> : null}
                        </td>
                        <td className="px-3 py-2">{row.ae_name ?? "Nobody"}</td>
                        <td className="px-3 py-2">{row.sdr_name ?? "Nobody"}</td>
                        <td className="px-3 py-2">
                          {row.deal_name ? (
                            <>
                              {row.deal_name}
                              <span className="block text-xs text-fg-muted">
                                Owner {row.deal_owner_name ?? "nobody"}, SDR {row.deal_sdr_name ?? "nobody"}
                              </span>
                            </>
                          ) : null}
                        </td>
                        <td className="px-3 py-2 text-fg-muted">{row.suggested_fix}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </CardBody>
            </Card>
          ) : (
            <EmptyState title="Nothing needs an owner" description="Every live account has an AE and an SDR, and every open deal matches its account." />
          )}
          <p className="text-xs text-fg-muted">
            {data.deals_without_account ? `${data.deals_without_account} open deals have no account (a note, not a flag). ` : ""}Accounts still waiting in sourcing's backlog are left out, and Marketing's own owners are a separate lane.
          </p>
        </>
      )}
    </section>
  );
}
