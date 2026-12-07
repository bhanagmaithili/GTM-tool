import { ArrowLeft, Megaphone } from "lucide-react";
import { Fragment, useState } from "react";
import { Link } from "react-router-dom";

import { formatDate } from "@/shared/lib/format";
import { Button, Card, EmptyState, ErrorState, IconMark, Page, PageHeader, Skeleton, Tag, Toolbar } from "@/shared/ui";
import { type Campaign, type CrmNumbers, type Days, type PlatformNumbers, useCampaigns } from "./overviewApi";

const usd = (v: string | number | null, digits = 2) => (v === null ? "" : Number(v).toLocaleString("en-US", { style: "currency", currency: "USD", maximumFractionDigits: digits, minimumFractionDigits: digits }));
const num = (n: number) => n.toLocaleString("en-US");
const pct = (v: string | null) => (v === null ? "" : `${Number(v).toFixed(2)}%`);
const Td = ({ children, className = "" }: { children: React.ReactNode; className?: string }) => <td className={`px-2 py-1.5 text-right tabular-nums ${className}`}>{children}</td>;

function PlatformCells({ p }: { p: PlatformNumbers }) {
  return <><Td>{num(p.impressions)}</Td><Td>{num(p.clicks)}</Td><Td>{pct(p.ctr)}</Td><Td>{usd(p.cpc)}</Td><Td>{usd(p.spend)}</Td><Td>{Number(p.conversions).toLocaleString("en-US")}</Td><Td>{pct(p.conversion_rate)}</Td><Td>{usd(p.cost_per_conversion)}</Td></>;
}
function CrmCells({ c }: { c: CrmNumbers }) {
  return <><Td className="border-l border-line-subtle">{num(c.leads)}</Td><Td>{pct(c.lead_rate)}</Td><Td>{usd(c.cost_per_lead)}</Td><Td>{num(c.mqls)}</Td><Td>{usd(c.cost_per_mql)}</Td><Td>{num(c.sqls)}</Td><Td>{usd(c.pipeline_usd, 0)}</Td><Td>{num(c.closed_won)}</Td></>;
}
const NoCrm = () => <td colSpan={8} className="border-l border-line-subtle px-2 py-1.5 text-xs text-fg-muted">CRM numbers are for the whole campaign: the UTM carries the campaign.</td>;

function Row({ c }: { c: Campaign }) {
  const [open, setOpen] = useState(false);
  const deeper = c.ad_groups.length > 0;
  return (
    <>
      <tr className="border-t border-line-subtle">
        <td className="px-4 py-1.5">
          <div className="flex items-center gap-2">
            {deeper ? <button type="button" aria-expanded={open} aria-label={`${open ? "Hide" : "Show"} ad groups of ${c.campaign}`} className="text-xs underline focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none" onClick={() => setOpen(!open)}>{open ? "Hide" : "Ad groups"}</button> : null}
            <span className="font-medium">{c.campaign}</span>
            {!c.matched ? <Tag color="amber">No leads matched</Tag> : null}
          </div>
          <div className="text-xs text-fg-muted">{c.channel}</div>
        </td>
        <PlatformCells p={c.platform} />
        <CrmCells c={c.crm} />
      </tr>
      {open ? c.ad_groups.map((g) => (
        <Fragment key={g.name ?? "none"}>
          <tr className="border-t border-line-subtle bg-surface-muted/40"><td className="py-1.5 pl-10 text-sm">{g.name ?? "No ad group"}</td><PlatformCells p={g.platform} /><NoCrm /></tr>
          {g.ads.map((a) => <tr key={a.name} className="border-t border-line-subtle bg-surface-muted/20"><td className="py-1.5 pl-16 text-sm text-fg-muted">{a.name}</td><PlatformCells p={a.platform} /><NoCrm /></tr>)}
        </Fragment>
      )) : null}
    </>
  );
}

/** Marketing > Workflows > Campaigns and spend: each campaign, with its ad groups and ads where the export names them, in two labelled groups. From the ad platform: impressions, clicks, CTR, CPC, spend and the platform's own conversions. From the CRM: leads, MQLs, SQLs and pipeline placed by utm_campaign.
 * The platform counts conversions its own way, so the two groups are shown side by side and rarely agree. Reads the uploaded LinkedIn and Reddit exports. Read only. */
export default function CampaignsSpendPage() {
  const [days, setDays] = useState<Days>(30);
  const [channel, setChannel] = useState<string | null>(null);
  const q = useCampaigns(days);
  const o = q.data;
  const channels = [...new Set((o?.campaigns ?? []).map((c) => c.channel))];
  const shown = (o?.campaigns ?? []).filter((c) => !channel || c.channel === channel);
  return (
    <Page>
      <PageHeader
        icon={<IconMark><Megaphone /></IconMark>}
        eyebrow={<Link to="/marketing" className="inline-flex items-center gap-1 font-medium text-fg hover:underline focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"><ArrowLeft className="size-3.5" /> Back</Link>}
        title="Campaigns and spend"
        description="What each campaign cost, and what it brought. The ad platform's numbers and the CRM's are shown apart: the platform counts conversions its own way."
      />
      <Toolbar>
        {([7, 30, 90] as Days[]).map((d) => <Button key={d} size="sm" variant={days === d ? "primary" : "secondary"} onClick={() => setDays(d)}>Last {d} days</Button>)}
        {channels.length > 1 ? <span className="ml-2 flex gap-1" role="group" aria-label="Channel"><Button size="sm" variant={channel === null ? "primary" : "secondary"} onClick={() => setChannel(null)}>All</Button>{channels.map((c) => <Button key={c} size="sm" variant={channel === c ? "primary" : "secondary"} onClick={() => setChannel(c)}>{c}</Button>)}</span> : null}
        {o ? <span className="ml-2 text-xs text-fg-muted">{formatDate(o.period.start)} to {formatDate(o.period.end)} (India time)</span> : null}
      </Toolbar>
      <div className="flex flex-col gap-4 p-4 md:p-6">
        {q.error ? <ErrorState title="Campaigns could not be loaded" /> : !o ? <Skeleton className="h-64" /> : (
          <>
            {!o.campaigns.length ? <EmptyState title="No campaign spend in this period" description="Upload a LinkedIn or Reddit export on the Ads page. Its campaigns, ad groups and ads appear here." /> : (
              <Card className="overflow-x-auto" aria-label="Campaigns">
                <table className="w-full min-w-[1100px] text-sm">
                  <thead>
                    <tr className="text-xs text-fg-muted"><th className="px-4 py-1" /><th colSpan={8} className="px-2 py-1 text-left font-semibold text-fg">From the ad platform</th><th colSpan={8} className="border-l border-line-subtle px-2 py-1 text-left font-semibold text-fg">From the CRM</th></tr>
                    <tr className="text-right text-xs text-fg-muted"><th className="px-4 py-1 text-left">Campaign</th>{["Impressions", "Clicks", "CTR", "CPC", "Spend", "Conversions", "Conv. rate", "Cost per conv."].map((h) => <th key={h} className="px-2 py-1 font-medium">{h}</th>)}{["Leads", "Lead rate", "Cost per lead", "MQLs", "Cost per MQL", "SQLs", "Pipeline", "Won"].map((h, i) => <th key={h} className={`px-2 py-1 font-medium ${i === 0 ? "border-l border-line-subtle" : ""}`}>{h}</th>)}</tr>
                  </thead>
                  <tbody>{shown.map((c) => <Row key={`${c.channel}-${c.campaign_id ?? c.campaign}`} c={c} />)}</tbody>
                </table>
              </Card>
            )}
            {o.unmatched.length ? (
              <Card className="flex flex-col gap-2 p-4" aria-label="Not matched to a campaign">
                <h2 className="text-base font-semibold">Not matched to a campaign</h2>
                <p className="text-xs text-fg-muted">Paid-channel people whose utm_campaign is empty or matches no uploaded campaign. {o.totals.unmatched_leads} in all. For a channel with no export (Google Ads today) these are its campaigns.</p>
                <table className="w-full text-sm">
                  <thead><tr className="text-left text-xs text-fg-muted"><th className="py-1">Channel</th><th>utm_campaign</th><th className="text-right">Leads</th><th className="text-right">MQLs</th><th className="text-right">SQLs</th><th className="text-right">Pipeline</th></tr></thead>
                  <tbody>{o.unmatched.map((u) => <tr key={`${u.channel}-${u.utm_campaign}`} className="border-t border-line-subtle"><td className="py-1.5">{u.channel}</td><td>{u.utm_campaign ?? <span className="text-fg-muted">No campaign tag</span>}</td><td className="text-right tabular-nums">{num(u.leads)}</td><td className="text-right tabular-nums">{num(u.mqls)}</td><td className="text-right tabular-nums">{num(u.sqls)}</td><td className="text-right tabular-nums">{usd(u.pipeline_usd, 0)}</td></tr>)}</tbody>
                </table>
              </Card>
            ) : null}
            <p className="text-xs text-fg-muted">
              Platform numbers come from the uploaded ad exports (LinkedIn and Reddit){o.as_of ? `, last upload ${formatDate(o.as_of)}` : ""}; the same days uploaded twice count once, and a row that covers several days is spread over them. US dollars only{o.left_out_currencies.length ? `; left out, not in US dollars: ${o.left_out_currencies.join(", ")}` : ""}.
              CRM numbers match on utm_campaign (the campaign's name or ID). Google Ads keywords and search terms need the Google Ads connection and are not shown yet.
            </p>
          </>
        )}
      </div>
    </Page>
  );
}
