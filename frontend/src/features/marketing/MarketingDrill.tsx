import { Download } from "lucide-react";
import { Link } from "react-router-dom";

import { useListMarketingAccounts, useListMarketingDeals } from "@/shared/api/generated/marketing/marketing";
import type { ListMarketingAccountsParams, MarketingAccount, MarketingDeal } from "@/shared/api/generated/model";
import { datedFilename, downloadCsv, toCsv } from "@/shared/lib/csv";
import { formatDate, formatDay, formatNumber, formatRelative } from "@/shared/lib/format";
import { money } from "@/shared/lib/money";
import { Button, Dialog, EmptyState, ErrorState, Skeleton, Tag } from "@/shared/ui";
import { DealStage } from "./DealStage";

export type Drill = { kind: "accounts"; title: string; params: Omit<ListMarketingAccountsParams, "days"> } | { kind: "deals"; title: string; milestone: string };

const slug = (title: string) =>
  title
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/(^-|-$)/g, "");

function accountsCsv(rows: MarketingAccount[]) {
  const header = ["Account", "Channel", "Added", "SDR", "AE", "Assigned", "First touch", "Hand-off", "Demo scheduled", "Demo done", "Won", "Deal", "Deal stage"];
  const yes = (value: boolean) => (value ? "Yes" : "No");
  return toCsv([
    header,
    ...rows.map((r) => [
      r.name,
      r.channel_label,
      r.added_at.slice(0, 10),
      r.sdr?.name,
      r.owner?.name,
      r.assigned_at?.slice(0, 10),
      r.first_touch_at?.slice(0, 10),
      r.pickup.replaceAll("_", " "),
      yes(r.demo_scheduled),
      yes(r.demo_done),
      yes(r.won),
      r.deal?.name,
      r.deal?.stage_label,
    ]),
  ]);
}

function dealsCsv(rows: MarketingDeal[]) {
  const header = ["Deal", "Account", "AE", "SDR", "Reached on", "Date of meeting", "Meeting booked with", "Asset", "Value", "Currency", "Events"];
  return toCsv([
    header,
    ...rows.map((r) => [r.name, r.account?.name, r.owner?.name, r.sdr?.name, r.reached_at.slice(0, 10), r.meeting_date, r.meeting_with, r.asset_title ?? r.asset, r.value, r.currency, r.events.join("; ")]),
  ]);
}

function Accounts({ rows }: { rows: MarketingAccount[] }) {
  return (
    <ul className="divide-y divide-line-subtle">
      {rows.map((r) => (
        <li key={r.id} className="flex items-start gap-3 py-2 text-sm">
          <div className="min-w-0 flex-1">
            <Link to={`/accounts/${r.id}`} className="font-medium text-fg hover:underline">
              {r.name}
            </Link>
            {r.shared ? (
              <Tag color="blue" className="ml-1.5" title="Also in Accounts with its sourcing team; the owners shown are its marketing AE and SDR.">
                In Accounts
              </Tag>
            ) : null}
            <p className="text-xs text-fg-muted">
              {r.channel_label} · added {formatDate(r.added_at)} · {[r.sdr?.name, r.owner?.name].filter(Boolean).join(" / ") || "unassigned"}
              {r.first_touch_at ? ` · first touch ${formatRelative(r.first_touch_at)}` : " · not touched yet"}
            </p>
          </div>
          <DealStage deal={r.deal} won={r.won} />
        </li>
      ))}
    </ul>
  );
}

function Deals({ rows }: { rows: MarketingDeal[] }) {
  return (
    <ul className="divide-y divide-line-subtle">
      {rows.map((r) => (
        <li key={r.id} className="flex items-start gap-3 py-2 text-sm">
          <div className="min-w-0 flex-1">
            <Link to={`/deals/${r.id}`} className="font-medium text-fg hover:underline">
              {r.name}
            </Link>
            <p className="text-xs text-fg-muted">
              {[r.account?.name, r.owner?.name ? `AE ${r.owner.name}` : "", r.sdr?.name ? `SDR ${r.sdr.name}` : ""].filter(Boolean).join(" · ")}
            </p>
            <p className="text-xs text-fg-subtle">
              Reached {formatDate(r.reached_at)}
              {r.meeting_date ? ` · meeting ${formatDay(r.meeting_date)}` : ""}
              {r.meeting_with ? ` with ${r.meeting_with}` : ""}
              {r.asset ? ` · asset ${r.asset_title ?? r.asset}` : ""}
            </p>
          </div>
          <span className="shrink-0 text-fg tabular-nums">{r.value !== null ? money(r.value, r.currency) : ""}</span>
        </li>
      ))}
    </ul>
  );
}

/** The accounts or deals behind a number, to open or take away as CSV. */
export function MarketingDrill({ drill, days, onClose }: { drill: Drill; days: number; onClose: () => void }) {
  const accounts = useListMarketingAccounts({ days, ...(drill.kind === "accounts" ? drill.params : {}) }, { query: { enabled: drill.kind === "accounts" } });
  const deals = useListMarketingDeals({ days, milestone: drill.kind === "deals" ? drill.milestone : "" }, { query: { enabled: drill.kind === "deals" } });
  const query = drill.kind === "accounts" ? accounts : deals;
  const count = query.data?.length;

  const download = () => {
    if (drill.kind === "accounts" && accounts.data) downloadCsv(datedFilename(`marketing-${slug(drill.title)}`), accountsCsv(accounts.data));
    if (drill.kind === "deals" && deals.data) downloadCsv(datedFilename(`marketing-${slug(drill.title)}-deals`), dealsCsv(deals.data));
  };

  return (
    <Dialog
      open
      side="right"
      onOpenChange={(open) => !open && onClose()}
      title={drill.title}
      description={
        query.isError
          ? undefined
          : count === undefined
            ? "Loading…"
            : `${formatNumber(count)} ${drill.kind === "accounts" ? (count === 1 ? "account" : "accounts") : count === 1 ? "deal" : "deals"}`
      }
      footer={
        <Button disabled={!count} onClick={download}>
          <Download /> Export CSV
        </Button>
      }
    >
      {query.isLoading ? (
        <Skeleton className="h-40" />
      ) : query.isError ? (
        <ErrorState title="These records didn't load" action={<Button onClick={() => void query.refetch()}>Try again</Button>} />
      ) : !count ? (
        <EmptyState title="Nothing here" description="No records behind this number in the range." />
      ) : drill.kind === "accounts" ? (
        <Accounts rows={accounts.data ?? []} />
      ) : (
        <Deals rows={deals.data ?? []} />
      )}
    </Dialog>
  );
}
