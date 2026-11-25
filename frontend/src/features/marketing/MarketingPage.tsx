import { keepPreviousData } from "@tanstack/react-query";
import { Gauge, Inbox, Plus } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";

import { AddLeadDialog } from "@/features/intake/AddLeadDialog";
import { AddProspectDialog } from "@/features/prospects/AddProspectDialog";
import { useGetLeadInbox } from "@/shared/api/generated/intake/intake";
import { useGetMarketingSummary } from "@/shared/api/generated/marketing/marketing";
import { useListTeamMembers } from "@/shared/api/generated/team/team";
import { adminHere } from "@/shared/session/marketing";
import { useMe } from "@/shared/session/me";
import { useMarketingLinks } from "./useMarketingLinks";
import { Beacon, Button, ErrorState, IconMark, Page, PageHeader, Segmented, Skeleton } from "@/shared/ui";
import { AbmHuntList } from "./abm/AbmHuntList";
import { ProposalsCard } from "./abm/ProposalsCard";
import { AssetsPanel } from "./assets/AssetsPanel";
import { ReviewNumbersCard } from "./ReviewNumbersCard";
import { AdsUpload } from "./ads/AdsUpload";
import { AttributionTable } from "./AttributionTable";
import { ChannelTable } from "./ChannelTable";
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
  // Admins, and the marketing role here: it adds leads and hands them to reps as an admin would.
  const links = useMarketingLinks();
  const manages = adminHere(me, true) && !links.readOnly;
  const { range, setRange } = useMarketingRange();
  const refresh = useRefreshMarketing();
  const summary = useGetMarketingSummary({ days: range.days }, { query: { placeholderData: keepPreviousData } });
  // What's waiting is what the inbox's New tab shows: the Sales queue and the Unclear one, not Partnership leads (they wait in the Partnerships inbox) and not tests.
  const inbox = useGetLeadInbox({ side: "sales", tab: "new", limit: 1 }, { query: { staleTime: 60_000 } }).data;
  const unclear = useGetLeadInbox({ side: "unclear", tab: "new", limit: 1 }, { query: { staleTime: 60_000 } }).data?.tab_counts?.new ?? 0;
  const inSales = inbox?.tab_counts?.new ?? 0;
  const waiting = inSales + unclear;
  // The inbox opens on its Sales queue, so when only Unclear has leads Review opens that one.
  const review = !inSales && unclear ? `${links.inbound}?side=unclear` : links.inbound;
  // One lead typed in by hand, for whoever the server lets work the lead inbox; it runs as Sales, so nothing is tagged Marketing.
  const addsLead = Boolean(inbox?.can_approve) && !me?.view_only;
  // A lead approver hands unassigned leads to an SDR from the Hand-off list too; the server lets approvers do this for Marketing Inbound accounts only.
  const assigns = manages || (addsLead && !links.readOnly);
  const { data: team } = useListTeamMembers({ query: { staleTime: FIVE_MINUTES, enabled: assigns } });
  const [drill, setDrill] = useState<Drill | null>(null);
  const [adding, setAdding] = useState(false);
  const s = summary.data;
  const navigate = useNavigate();

  return (
    <Page>
      <PageHeader
        icon={
          <IconMark>
            <Gauge />
          </IconMark>
        }
        title="Marketing dashboard"
        description={`Leads marketing brought in ${range.phrase}, how fast sales picked them up, and what they turned into.`}
        actions={
          <>
            <Segmented label="Range" options={RANGES.map(({ value, label }) => ({ value, label }))} value={range.value} onChange={setRange} />
            <Button asChild size="sm" variant="ghost">
              <Link to={review}>
                <Inbox /> Lead inbox {waiting ? <span className="rounded-full bg-brand-soft px-1.5 text-xs text-fg tabular-nums">{waiting}</span> : null}
              </Link>
            </Button>
            {manages || addsLead ? (
              <Button size="sm" variant="primary" onClick={() => setAdding(true)}>
                <Plus /> Add lead
              </Button>
            ) : null}
          </>
        }
      />
      <div className="flex flex-col gap-5 px-4 py-5 md:px-6">
        {waiting ? (
          <Link
            to={review}
            className="flex items-center gap-2.5 rounded-lg border border-brand/40 bg-brand-soft px-3 py-2 text-sm text-fg transition-colors duration-(--ui-duration-fast) motion-rise hover:border-brand focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
          >
            {/* The beacon: leads are waiting right now. */}
            <Beacon className="mx-1" />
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
              <PickupQueue days={range.days} pickup={s.pickup} windowHours={s.pickup_window_hours} team={assigns ? team : undefined} />
              <ChannelTable
                channels={s.channels}
                onOpen={(row, step) =>
                  setDrill({ kind: "accounts", title: `${row.label}: ${s.funnel.find((f) => f.key === step)?.label ?? step}`, params: { reached: step, channel: row.value } })
                }
              />
            </div>
            <AttributionTable days={range.days} />
            <AdsUpload />
            <AbmHuntList />
            <ProposalsCard />
            <AssetsPanel />
            <ReviewNumbersCard />
          </>
        )}
      </div>
      {drill ? <MarketingDrill drill={drill} days={range.days} onClose={() => setDrill(null)} /> : null}
      {adding && manages ? <AddProspectDialog origin="marketing" allowNewAccount onAdded={refresh} onClose={() => setAdding(false)} /> : null}
      {adding && !manages ? (
        <AddLeadDialog
          onClose={() => setAdding(false)}
          onDone={() => {
            setAdding(false);
            refresh();
          }}
          onExisting={(found) => {
            setAdding(false);
            void navigate(`${links.inbound}?q=${encodeURIComponent(found.email)}`);
          }}
        />
      ) : null}
    </Page>
  );
}

export default MarketingPage;
