import { useState } from "react";
import { Link } from "react-router-dom";

import type { MarketingSummary } from "@/shared/api/generated/model";
import { formatNumber } from "@/shared/lib/format";
import { UNASSIGNED_LEADS } from "../queue/kinds/targets";
import { compactMoney } from "@/shared/lib/money";

function Number_({ label, value, detail }: { label: string; value: string; detail?: string }) {
  return (
    <div className="min-w-0">
      <p className="text-xl font-semibold tracking-tight text-fg tabular-nums">{value}</p>
      <p className="truncate text-xs text-fg-muted">{label}</p>
      {detail ? <p className="truncate text-xs text-fg-subtle">{detail}</p> : null}
    </div>
  );
}

/** Marketing's numbers, the same as Marketing inbound: the one that matters is who's waiting on sales. */
export function InboundBlock({ summary: m, canAssign }: { summary: MarketingSummary | undefined; canAssign: boolean }) {
  const [open, setOpen] = useState(false);
  if (!m) return null;
  const waiting = m.pickup.unassigned + m.pickup.overdue;
  const hours = m.hours_to_first_touch;
  return (
    <section aria-label="Inbound" data-tour="myday-team" className="flex min-w-0 flex-col gap-3">
      <h2 className="text-xs font-medium tracking-wide text-fg-subtle uppercase">Inbound · last {m.days} days</h2>
      <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">
        <Number_ label="Leads added" value={formatNumber(m.prospects_added)} />
        <Number_ label="Waiting on sales" value={formatNumber(waiting)} detail={`${m.pickup.unassigned} unassigned · ${m.pickup.overdue} past ${m.pickup_window_hours}h`} />
        <Number_ label="First touch" value={hours === null || hours === undefined ? "—" : `${Math.round(hours)}h`} detail="Median" />
        <Number_ label="Won from inbound" value={compactMoney(m.won_value)} />
      </div>
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs">
        {canAssign && m.pickup.unassigned ? (
          <Link to={UNASSIGNED_LEADS} className="text-accent hover:underline">
            Assign {m.pickup.unassigned} unassigned →
          </Link>
        ) : null}
        {m.channels.length ? (
          <button type="button" aria-expanded={open} onClick={() => setOpen((current) => !current)} className="text-fg-muted hover:text-fg">
            By channel {open ? "▾" : "▸"}
          </button>
        ) : null}
      </div>
      {open ? (
        <ul className="flex flex-col gap-1 text-sm">
          {[...m.channels]
            .sort((a, b) => b.added - a.added)
            .map((channel) => (
              <li key={channel.value || "none"} className="flex items-baseline gap-2">
                <span className="min-w-0 flex-1 truncate text-fg">{channel.label}</span>
                <span className="text-xs text-fg-muted tabular-nums">{formatNumber(channel.added)} added</span>
              </li>
            ))}
        </ul>
      ) : null}
    </section>
  );
}
