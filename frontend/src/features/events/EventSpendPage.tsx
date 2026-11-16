import { Coins } from "lucide-react";
import { useState } from "react";
import { Link, Navigate } from "react-router-dom";

import { useEventSpend } from "@/shared/api/generated/events/events";
import type { CategorySpend, SpendAmount, SpendColumns, SpendEvent } from "@/shared/api/generated/model";
import { formatDay } from "@/shared/lib/format";
import { useAuth } from "@/shared/session/auth";
import { meCan } from "@/shared/session/can";
import { useMe } from "@/shared/session/me";
import { APPROVALS_CAPABILITIES, isFinanceRole } from "@/shared/session/roles";
import { EmptyState, ErrorState, IconMark, Page, PageHeader, Select, Skeleton } from "@/shared/ui";

/** Whole amounts show without decimals; anything with cents shows both, so nothing is rounded away. */
const money = (cents: number, currency: string) => new Intl.NumberFormat("en", { style: "currency", currency, minimumFractionDigits: cents % 100 === 0 ? 0 : 2, maximumFractionDigits: 2 }).format(cents / 100);
const CATEGORY_LABELS: Record<string, string> = { travel: "Travel", booth: "Booth", goodies: "Goodies", shipping: "Shipping", other: "Other" };
const STATUSES = ["Proposed", "Qualified", "Quoted", "Approved", "Confirmed", "Done"];

/** One line per currency, never added together; nothing at all shows as a dash. */
function Amounts({ amounts = [], label }: { amounts?: SpendAmount[]; label: string }) {
  if (amounts.length === 0) return <span className="text-fg-subtle" aria-label={`${label}: none`}>—</span>;
  return (
    <ul className="space-y-0.5 tabular-nums">
      {amounts.map((line) => (
        <li key={line.currency}>{money(line.amount_cents, line.currency)}</li>
      ))}
    </ul>
  );
}

function Logistics({ categories = [] }: { categories?: CategorySpend[] }) {
  const used = categories.filter((category) => (category.amounts ?? []).length > 0);
  if (used.length === 0) return <span className="text-fg-subtle" aria-label="Logistics: none">—</span>;
  return (
    <ul className="space-y-1">
      {used.map((category) => (
        <li key={category.category} className="flex flex-wrap gap-x-2">
          <span className="text-fg-muted">{CATEGORY_LABELS[category.category] ?? category.category}</span>
          <Amounts amounts={category.amounts} label={category.category} />
        </li>
      ))}
    </ul>
  );
}

const CELL = "px-3 py-2.5 align-top text-left text-sm";

function Cells({ row }: { row: SpendColumns }) {
  return (
    <>
      <td className={CELL}><Amounts amounts={row.expected_cost} label="Expected cost" /></td>
      <td className={CELL}><Logistics categories={row.logistics} /></td>
      <td className={CELL}><Amounts amounts={row.approved} label="Approved" /></td>
      <td className={CELL}><Amounts amounts={row.pending} label="Pending approval" /></td>
      <td className={CELL}><Amounts amounts={row.spend_lines} label="Spend lines" /></td>
    </>
  );
}

/**
 * What each event is expected to cost, what its logistics hold, and what its approval requests ask for, with a total per currency.
 * Read only. Amounts are never converted or added across currencies; only approved requests count as approved spend; there is no
 * "paid" figure because no payment is read. Finance sees this page without links into the event pages.
 */
export default function EventSpendPage() {
  const { user } = useAuth();
  const { data: me } = useMe();
  const [year, setYear] = useState("");
  const [status, setStatus] = useState("");
  const query = useEventSpend({ ...(year ? { year: Number(year) } : {}), ...(status ? { status: status as "Done" } : {}) });
  if (me && !APPROVALS_CAPABILITIES.some((capability) => meCan(me, capability))) return <Navigate to="/" replace />;
  const linkEvents = !isFinanceRole(user?.role);
  const body = (() => {
    if (query.isLoading) return <Skeleton className="h-64" />;
    if (query.error || !query.data) return <ErrorState title="Event spend didn't load" />;
    const data = query.data;
    if (data.events.length === 0) return <EmptyState title="No events to show" description={year || status ? "No event matches these filters." : "Events appear here once they are added."} />;
    return (
      <div className="overflow-x-auto rounded-lg border border-line bg-surface" data-tour="event-spend-table">
        <table className="w-full min-w-[980px] border-collapse">
          <thead>
            <tr className="border-b border-line bg-surface-raised text-xs font-medium text-fg-muted">
              <th scope="col" className="px-3 py-2 text-left">Event</th>
              <th scope="col" className="px-3 py-2 text-left">Expected cost</th>
              <th scope="col" className="px-3 py-2 text-left">Logistics entered</th>
              <th scope="col" className="px-3 py-2 text-left">Approved requests</th>
              <th scope="col" className="px-3 py-2 text-left">Pending approval</th>
              <th scope="col" className="px-3 py-2 text-left">Spend lines entered</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-line-subtle">
            {data.events.map((event: SpendEvent) => (
              <tr key={event.id}>
                <th scope="row" className={`${CELL} font-medium text-fg`}>
                  {linkEvents ? <Link to={`/events/${event.id}`} className="hover:underline" title="Open the event page">{event.name}</Link> : event.name}
                  <p className="text-xs font-normal text-fg-muted">{[event.status, event.date_start ? formatDay(event.date_start) : null].filter(Boolean).join(" · ")}</p>
                </th>
                <Cells row={event} />
              </tr>
            ))}
          </tbody>
          <tfoot>
            <tr className="border-t-2 border-line bg-surface-raised font-medium" data-tour="event-spend-totals">
              <th scope="row" className={CELL}>
                Total per currency
                <p className="text-xs font-normal text-fg-muted">{data.currencies.length > 1 ? `${data.currencies.join(", ")}: kept apart, never converted` : "Never converted"}</p>
              </th>
              <Cells row={data.totals} />
            </tr>
          </tfoot>
        </table>
      </div>
    );
  })();
  const years = query.data?.years ?? [];
  return (
    <Page>
      <PageHeader
        icon={<IconMark><Coins /></IconMark>}
        title="Event spend"
        description="Each event's expected cost, the logistics costs entered, the approval requests and the spend lines entered on the event, with totals per currency. Amounts are never converted, only approved requests count as approved spend, and spend lines are entered amounts shown apart from it. This page only reads: nothing is paid or sent from here."
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <Select aria-label="Year" value={year} onChange={(change) => setYear(change.target.value)} className="w-32">
              <option value="">All years</option>
              {years.map((value) => (
                <option key={value} value={String(value)}>{value}</option>
              ))}
            </Select>
            <Select aria-label="Stage" value={status} onChange={(change) => setStatus(change.target.value)} className="w-36">
              <option value="">All stages</option>
              {STATUSES.map((value) => (
                <option key={value} value={value}>{value}</option>
              ))}
            </Select>
          </div>
        }
      />
      {body}
    </Page>
  );
}
