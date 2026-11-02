import { keepPreviousData } from "@tanstack/react-query";
import { Briefcase, Headset, Radar, Tags } from "lucide-react";

import { useGetAnalyticsAccounts } from "@/shared/api/generated/analytics/analytics";
import type { AccountRow } from "@/shared/api/generated/model";
import { formatNumber } from "@/shared/lib/format";
import { Card, CardBody, CardHeader, ErrorState, Skeleton } from "@/shared/ui";
import { BarList } from "../charts/BarList";
import { StatTile } from "../charts/StatTile";
import { v2Params, type AnalyticsScope } from "../useAnalyticsScope";
import { CardTitle } from "./CardTitle";
import { NumberTable, type Column } from "./NumberTable";
import { share } from "./share";

const STATUS: Record<string, string> = { none: "No status", in_progress: "In progress", not_a_fit: "Not a fit", cold: "Cold", meeting_booked: "Meeting booked", in_pipeline: "In pipeline", dnd: "Do not contact", reach_out_later: "Reach out later", meeting_done: "Meeting done" };
const KINDS: Record<string, string> = { buying_signal: "Buying signal", deal_acceleration: "Deal speeding up", deal_risk: "Deal at risk", champion_moved: "Champion moved" };
const SEGMENTS: Record<string, string> = { active: "Active deals", hot: "Hot", warm: "Warm", longtail: "Long tail", client: "Clients" };

const COLUMNS: Column<AccountRow>[] = [
  { key: "n", label: "Accounts", value: (r) => r.n },
  { key: "parked", label: "Parked", hint: "Not a fit, cold or do not contact.", value: (r) => r.parked },
  { key: "no_people", label: "No people", hint: "Not parked, and no contact on the account.", value: (r) => r.no_people, alert: (r) => r.no_people >= 10 },
  { key: "never", label: "Never touched", hint: "Not parked, and nobody has ever touched anyone there.", value: (r) => r.never },
  { key: "quiet", label: "Quiet 30 days", hint: "Not parked, and no touch on anyone there in 30 days.", value: (r) => r.quiet_30, sub: (r) => share(r.quiet_30, r.n - r.parked, "of live") },
  { key: "deal", label: "Open deal", value: (r) => r.open_deal },
  { key: "alerts", label: "Intent alerts", hint: "Accounts with an open intent alert. In silent mode, nobody was told.", value: (r) => r.w_alerts },
];

/** Who holds which accounts, and how many of them are actually being worked. */
export function AccountsView({ scope }: { scope: AnalyticsScope }) {
  const accounts = useGetAnalyticsAccounts(v2Params(scope), { query: { placeholderData: keepPreviousData } });
  if (accounts.isLoading) return <Skeleton className="h-96" />;
  if (accounts.error || !accounts.data) return <ErrorState title="Couldn't load accounts" />;
  const { aes, sdrs, no_owner: noOwner, no_owner_parked: noOwnerParked, sdr_live: live, sdr_quiet: quiet, status, watch, alerts, total } = accounts.data;
  const silent = alerts.reduce((sum, alert) => sum + (alert.other ?? 0), 0);
  return (
    <div data-tour="analytics-accounts" className="flex flex-col gap-5">
      <p className="text-xs text-fg-muted">As of now. The period above doesn't change these; Team, Reps and Geography do.</p>
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <StatTile label="All accounts" value={formatNumber(total)} detail="Live, once each" />
        <StatTile label="No owner" value={formatNumber(noOwner)} tone={noOwner ? "warn" : "default"} detail={`${formatNumber(noOwnerParked)} of them parked`} />
        <StatTile label="SDR accounts gone quiet" value={formatNumber(quiet)} tone={quiet ? "warn" : "default"} detail={`of ${formatNumber(live)} live, in 30 days`} />
        <StatTile label="Intent alerts open" value={formatNumber(alerts.reduce((sum, a) => sum + a.n, 0))} detail={silent ? `${formatNumber(silent)} in silent mode` : undefined} />
      </div>
      <Card className="min-w-0">
        <CardHeader title={<CardTitle icon={<Headset aria-hidden className="size-4 text-fg-muted" />}>By SDR</CardTitle>} />
        <NumberTable rows={sdrs} columns={COLUMNS} rowKey={(r) => r.id} first={{ label: "SDR on the account", value: (r) => r.name }} />
      </Card>
      <Card className="min-w-0">
        <CardHeader title={<CardTitle icon={<Briefcase aria-hidden className="size-4 text-fg-muted" />}>By AE</CardTitle>} />
        <NumberTable rows={aes} columns={COLUMNS} rowKey={(r) => r.id} first={{ label: "AE on the account", value: (r) => r.name }} />
      </Card>
      <div className="grid gap-5 lg:grid-cols-2">
        <Card className="min-w-0">
          <CardHeader title={<CardTitle icon={<Tags aria-hidden className="size-4 text-fg-muted" />}>Account status</CardTitle>} />
          <CardBody className="px-2 py-2">
            <BarList rows={status.map((row) => ({ key: row.key, label: STATUS[row.key] ?? row.key, value: row.n, display: formatNumber(row.n) }))} />
          </CardBody>
        </Card>
        <div className="flex min-w-0 flex-col gap-5">
          <Card className="min-w-0">
            <CardHeader title={<CardTitle icon={<Radar aria-hidden className="size-4 text-fg-muted" />} hint="Accounts the Intent agent watches, by segment, and how many it has checked.">Intent watchlist</CardTitle>} />
            <CardBody className="px-2 py-2">
              <BarList rows={watch.map((row) => ({ key: row.key, label: SEGMENTS[row.key] ?? row.key, value: row.n, display: formatNumber(row.n), secondary: `${formatNumber(row.other ?? 0)} checked` }))} />
            </CardBody>
          </Card>
          <Card className="min-w-0">
            <CardHeader title={<CardTitle icon={<Radar aria-hidden className="size-4 text-fg-muted" />}>Intent alerts open</CardTitle>} />
            <CardBody className="px-2 py-2">
              <BarList emptyText="No open alerts" rows={alerts.map((row) => ({ key: row.key, label: KINDS[row.key] ?? row.key, value: row.n, display: formatNumber(row.n), secondary: `${formatNumber(row.other ?? 0)} silent` }))} />
            </CardBody>
          </Card>
        </div>
      </div>
    </div>
  );
}
