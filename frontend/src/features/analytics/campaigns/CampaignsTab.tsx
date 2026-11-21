import { Send } from "lucide-react";
import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";

import { useGetAnalyticsCampaignFunnel } from "@/shared/api/generated/analytics/analytics";
import type { CampaignFunnelRow } from "@/shared/api/generated/model";
import { formatNumber } from "@/shared/lib/format";
import { Button, Card, CardHeader, ErrorState, Skeleton } from "@/shared/ui";
import { CardTitle } from "../journey/CardTitle";
import { v2Params, type AnalyticsScope } from "../useAnalyticsScope";
import { CampaignDetail, Honest } from "./CampaignDetail";
import { FunnelTable } from "./FunnelTable";
import { funnelColumns, TITLES, type FunnelMeasure } from "./funnelColumns";
import { NoCampaignSheet } from "./NoCampaignSheet";
import { PeopleSheet, type PeopleDrill } from "./PeopleSheet";
import { parentOf, useBreakups } from "./useBreakups";

/** Campaigns side by side with the same funnel, each row opening by channel then rep, and inside one the same funnel by step and by rep with channel. */
export function CampaignsTab({ scope }: { scope: AnalyticsScope }) {
  const [params, setParams] = useSearchParams();
  // The picked campaign lives in the URL, so a link opens the same campaign.
  const picked = params.get("campaign");
  const pick = (id: string | null) =>
    setParams((current) => {
      const next = new URLSearchParams(current);
      if (id) next.set("campaign", id);
      else next.delete("campaign");
      return next;
    });
  const [drill, setDrill] = useState<PeopleDrill | null>(null);
  const [noCampaign, setNoCampaign] = useState(false);
  const breakups = useBreakups(scope, picked);
  const { data, isLoading, error } = useGetAnalyticsCampaignFunnel(
    v2Params(scope),
  );
  const sheet = drill ? (
    <PeopleSheet drill={drill} scope={scope} onClose={() => setDrill(null)} />
  ) : noCampaign ? (
    <NoCampaignSheet scope={scope} onClose={() => setNoCampaign(false)} />
  ) : null;
  if (picked) {
    return (
      <>
        <CampaignDetail
          id={picked}
          scope={scope}
          back={() => pick(null)}
          open={setDrill}
          breakups={breakups}
        />
        {sheet}
      </>
    );
  }
  if (isLoading) return <Skeleton className="h-64" />;
  if (error || !data) return <ErrorState title="Couldn't load the campaigns" />;
  const people = (
    campaign: CampaignFunnelRow,
    measure: FunnelMeasure,
    rowKey: string,
    rowLabel: string,
  ) =>
    setDrill({
      sequenceId: campaign.id,
      campaign: campaign.label,
      measure,
      rowKey,
      rowLabel,
      title: TITLES[measure],
    });
  const columns = funnelColumns(data.note.min_for_a_rate, (row, measure) => {
    const campaign = row as CampaignFunnelRow;
    if (campaign.id) people(campaign, measure, "all", campaign.label);
    else if (row.key === "no_campaign") setNoCampaign(true);
  });
  const rows: CampaignFunnelRow[] = data.campaigns;
  return (
    <>
      <Card data-tour="analytics-campaign-funnel" className="min-w-0">
        <CardHeader
          title={
            <CardTitle
              icon={<Send aria-hidden className="size-4 text-fg-muted" />}
              hint="The same funnel for every campaign: sent, replies, how many were positive and negative, and the meetings booked from positive replies. Open a row to see it by channel, then by rep. Open a campaign for its steps and its reps."
            >
              Campaigns
            </CardTitle>
          }
        />
        {data.strip ? (
          <p className="flex flex-wrap gap-x-4 gap-y-1 px-4 pb-2 text-sm text-fg-muted" data-testid="campaign-strip">
            <Link to="/review-send" className="underline">{formatNumber(data.strip.drafts_waiting)} drafts waiting for approval</Link>
            <span>{formatNumber(data.strip.inboxes)} sending inboxes</span>
            <span>{formatNumber(data.strip.manual_linkedin)} LinkedIn steps by hand</span>
            {data.strip.drafts_by_rep.length ? <span>Waiting: {data.strip.drafts_by_rep.map((r) => `${r.name} ${formatNumber(r.waiting)}`).join(" · ")}</span> : null}
          </p>
        ) : null}
        <ul className="flex flex-wrap gap-2 px-4 pb-2">
          {rows.map((row) => (
            <li key={row.id}>
              <Button
                size="sm"
                variant="secondary"
                onClick={() => pick(row.id)}
              >
                {row.label}
              </Button>
            </li>
          ))}
        </ul>
        <FunnelTable
          rows={[...rows, ...(data.no_campaign ? [data.no_campaign] : []), data.total]}
          first="Campaign"
          columns={columns}
          empty="No campaign sent anything in this period"
          breakup={{
            state: breakups,
            // A campaign's row is that campaign's whole funnel; the last row is every campaign's.
            parent: (row) =>
              parentOf((row as CampaignFunnelRow).id ?? "all", "all"),
            min: data.note.min_for_a_rate,
            // The row for all campaigns has no list of people, so its lines' numbers are plain.
            drill: (row) => {
              const campaign = row as CampaignFunnelRow;
              return campaign.id
                ? (line, label, measure) =>
                    people(
                      campaign,
                      measure,
                      line.key,
                      `${campaign.label} · ${label}`,
                    )
                : undefined;
            },
            tour: "funnel-breakup",
          }}
        />
        {data.no_campaign ? (
          <p className="px-4 pt-2 text-xs text-fg-muted">
            No campaign: meetings no campaign reply led to; they have no replies by definition.
          </p>
        ) : null}
        <Honest note={data.note} />
      </Card>
      {sheet}
    </>
  );
}
