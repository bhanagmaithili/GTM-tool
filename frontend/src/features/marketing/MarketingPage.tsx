import { keepPreviousData } from "@tanstack/react-query";
import { Building2, Inbox, Megaphone, MoreHorizontal, Plus, Tags, Users } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";

import { AddProspectDialog } from "@/features/prospects/AddProspectDialog";
import { useGetLeadInbox } from "@/shared/api/generated/intake/intake";
import { useGetMarketingSummary } from "@/shared/api/generated/marketing/marketing";
import { useListTeamMembers } from "@/shared/api/generated/team/team";
import { useMe } from "@/shared/session/me";
import { Button, ErrorState, IconMark, Menu, MenuContent, MenuItem, MenuTrigger, Page, PageHeader, Segmented, Skeleton } from "@/shared/ui";
import { ChannelTable } from "./ChannelTable";
import { EventTagsDialog } from "./EventTagsDialog";
import { LeadFunnel } from "./LeadFunnel";
import { MarketingDrill, type Drill } from "./MarketingDrill";
import { MarketingPipeline } from "./MarketingPipeline";
import { PickupQueue } from "./PickupQueue";
import { RANGES, useMarketingRange } from "./useMarketingRange";
import { useRefreshMarketing } from "./useRefreshMarketing";

const FIVE_MINUTES = 5 * 60_000;

/** Marketing's home: the leads it brought in, how fast sales picks them up, and what they turn into. */
export function MarketingPage() {
  const { data: me } = useMe();
  const isAdmin = Boolean(me?.is_admin && !me.impersonated_by);
  const { range, setRange } = useMarketingRange();
  const refresh = useRefreshMarketing();
  const summary = useGetMarketingSummary({ days: range.days }, { query: { placeholderData: keepPreviousData } });
  const { data: team } = useListTeamMembers({ query: { staleTime: FIVE_MINUTES, enabled: isAdmin } });
  const [drill, setDrill] = useState<Drill | null>(null);
  const [adding, setAdding] = useState(false);
  const [importing, setImporting] = useState(false);
  const s = summary.data;
  const waiting = useGetLeadInbox({ status: "pending", limit: 1 }, { query: { staleTime: 60_000 } }).data?.counts.pending ?? 0;

  return (
    <Page>
      <PageHeader
        icon={
          <IconMark>
            <Megaphone />
          </IconMark>
        }
        title="Marketing inbound"
        description={`Leads marketing brought in ${range.phrase}, how fast sales picked them up, and what they turned into.`}
        actions={
          <>
            <Segmented label="Range" options={RANGES.map(({ value, label }) => ({ value, label }))} value={range.value} onChange={setRange} />
            <Button asChild size="sm" variant="ghost">
              <Link to="/marketing-inbound/inbox">
                <Inbox /> Lead inbox {waiting ? <span className="rounded-full bg-brand-soft px-1.5 text-xs text-fg tabular-nums">{waiting}</span> : null}
              </Link>
            </Button>
            <Button asChild size="sm" variant="ghost">
              <Link to="/accounts?origin=marketing">
                <Building2 /> Accounts
              </Link>
            </Button>
            <Button asChild size="sm" variant="ghost">
              <Link to="/prospects?origin=marketing">
                <Users /> Prospects
              </Link>
            </Button>
            {isAdmin ? (
              <>
                <Button size="sm" variant="primary" onClick={() => setAdding(true)}>
                  <Plus /> Add lead
                </Button>
                <Menu>
                  <MenuTrigger asChild>
                    <Button size="icon" variant="secondary" aria-label="More marketing actions">
                      <MoreHorizontal />
                    </Button>
                  </MenuTrigger>
                  <MenuContent align="end">
                    <MenuItem onSelect={() => setImporting(true)}>
                      <Tags /> Import from event tags
                    </MenuItem>
                  </MenuContent>
                </Menu>
              </>
            ) : null}
          </>
        }
      />
      <div className="flex flex-col gap-5 px-4 py-5 md:px-6">
        {waiting ? (
          <Link to="/marketing-inbound/inbox" className="flex items-center gap-2 rounded-lg border border-brand/40 bg-brand-soft px-3 py-2 text-sm text-fg hover:border-brand">
            <Inbox aria-hidden className="size-4 shrink-0" />
            <span className="flex-1">{waiting === 1 ? "1 new lead is waiting in the inbox." : `${waiting} new leads are waiting in the inbox.`}</span>
            <span className="font-medium">Review</span>
          </Link>
        ) : null}
        {summary.isLoading ? (
          Array.from({ length: 3 }, (_, index) => <Skeleton key={index} className="h-40" />)
        ) : summary.error || !s ? (
          <ErrorState title="Couldn't load the marketing numbers" action={<Button onClick={() => void summary.refetch()}>Try again</Button>} />
        ) : (
          <>
            <LeadFunnel summary={s} phrase={range.phrase} onOpen={(step) => setDrill({ kind: "accounts", title: step.label, params: { reached: step.key } })} />
            <MarketingPipeline
              tiles={s.pipeline}
              wonValue={s.won_value}
              phrase={range.phrase}
              onOpen={(tile) => setDrill({ kind: "deals", title: tile.label, milestone: tile.key })}
            />
            <div className="grid gap-5 xl:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
              <PickupQueue days={range.days} pickup={s.pickup} windowHours={s.pickup_window_hours} team={isAdmin ? team : undefined} />
              <ChannelTable
                channels={s.channels}
                onOpen={(row, step) =>
                  setDrill({ kind: "accounts", title: `${row.label}: ${s.funnel.find((f) => f.key === step)?.label ?? step}`, params: { reached: step, channel: row.value } })
                }
              />
            </div>
          </>
        )}
      </div>
      {drill ? <MarketingDrill drill={drill} days={range.days} onClose={() => setDrill(null)} /> : null}
      {adding ? <AddProspectDialog origin="marketing" allowNewAccount onAdded={refresh} onClose={() => setAdding(false)} /> : null}
      {importing ? <EventTagsDialog onClose={() => setImporting(false)} /> : null}
    </Page>
  );
}

export default MarketingPage;
