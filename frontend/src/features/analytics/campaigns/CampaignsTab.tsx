import { ChevronLeft, Send } from "lucide-react";
import { useState } from "react";

import {
  useGetAnalyticsCampaignDetail,
  useGetAnalyticsCampaignFunnel,
} from "@/shared/api/generated/analytics/analytics";
import type {
  CampaignFunnelRow,
  FunnelNote,
} from "@/shared/api/generated/model";
import { formatNumber } from "@/shared/lib/format";
import { Button, Card, CardHeader, ErrorState, Skeleton } from "@/shared/ui";
import { CardTitle } from "../journey/CardTitle";
import { v2Params, type AnalyticsScope } from "../useAnalyticsScope";
import { FunnelTable } from "./FunnelTable";
import { funnelColumns, type FunnelMeasure } from "./funnelColumns";
import { PeopleSheet, type PeopleDrill } from "./PeopleSheet";

const TITLES: Record<FunnelMeasure, string> = {
  sent: "Sent to",
  replies: "Replied",
  positive: "Positive replies",
  negative: "Negative replies",
  other: "Other replies",
  meetings: "Meetings booked",
  meetings_at_account: "Meeting at their account",
};

function Honest({ note }: { note: FunnelNote }) {
  const none = note.replies === 0;
  return (
    <p className="px-4 pb-3 text-xs text-fg-muted">
      {none
        ? "No replies in this period yet, so nothing to rate."
        : `${formatNumber(note.replies)} ${note.replies === 1 ? "reply" : "replies"} in the period, ${formatNumber(note.classified)} read as positive or negative. A rate under ${note.min_for_a_rate} is marked "few": it moves a lot on one reply.`}{" "}
      A meeting counts when it is booked within {note.meeting_window_days} days
      after a positive reply. No opens or clicks are tracked.
    </p>
  );
}

function Detail({
  id,
  scope,
  back,
  open,
}: {
  id: string;
  scope: AnalyticsScope;
  back: () => void;
  open: (drill: PeopleDrill) => void;
}) {
  const { data, isLoading, error } = useGetAnalyticsCampaignDetail(
    id,
    v2Params(scope),
  );
  if (isLoading) return <Skeleton className="h-64" />;
  if (error || !data) return <ErrorState title="Couldn't load this campaign" />;
  const columns = () =>
    funnelColumns(data.note.min_for_a_rate, (row, measure) =>
      open({
        sequenceId: id,
        campaign: data.name,
        measure,
        rowKey: row.key,
        rowLabel: row.label + (row.detail ? ` · ${row.detail}` : ""),
        title: TITLES[measure],
      }),
    );
  return (
    <div className="space-y-4">
      <Button size="sm" variant="secondary" onClick={back}>
        <ChevronLeft /> All campaigns
      </Button>
      <Card className="min-w-0">
        <CardHeader
          title={
            <CardTitle
              icon={<Send aria-hidden className="size-4 text-fg-muted" />}
              hint="Each step of the campaign. A reply counts at the last step sent before it."
            >
              {data.name} · by step
            </CardTitle>
          }
        />
        <FunnelTable
          rows={[data.total, ...data.steps]}
          first="Step"
          columns={columns()}
          empty="Nothing sent in this period"
        />
        <Honest note={data.note} />
      </Card>
      <Card className="min-w-0">
        <CardHeader
          title={
            <CardTitle
              icon={<Send aria-hidden className="size-4 text-fg-muted" />}
              hint="Who sent and on which channel. Calls show who dials, and a rep who doesn't shows no calls."
            >
              {data.name} · by rep and channel
            </CardTitle>
          }
        />
        <FunnelTable
          rows={data.reps}
          first="Rep"
          columns={columns()}
          empty="Nothing sent in this period"
        />
      </Card>
    </div>
  );
}

/** Campaigns side by side with the same funnel, and inside one the same funnel by step and by rep with channel. */
export function CampaignsTab({ scope }: { scope: AnalyticsScope }) {
  const [picked, setPicked] = useState<string | null>(null);
  const [drill, setDrill] = useState<PeopleDrill | null>(null);
  const { data, isLoading, error } = useGetAnalyticsCampaignFunnel(
    v2Params(scope),
  );
  const sheet = drill ? (
    <PeopleSheet drill={drill} scope={scope} onClose={() => setDrill(null)} />
  ) : null;
  if (picked) {
    return (
      <>
        <Detail
          id={picked}
          scope={scope}
          back={() => setPicked(null)}
          open={setDrill}
        />
        {sheet}
      </>
    );
  }
  if (isLoading) return <Skeleton className="h-64" />;
  if (error || !data) return <ErrorState title="Couldn't load the campaigns" />;
  const columns = funnelColumns(data.note.min_for_a_rate, (row, measure) => {
    const campaign = row as CampaignFunnelRow;
    if (campaign.id)
      setDrill({
        sequenceId: campaign.id,
        campaign: campaign.label,
        measure,
        rowKey: "all",
        rowLabel: campaign.label,
        title: TITLES[measure],
      });
  });
  const rows: CampaignFunnelRow[] = data.campaigns;
  return (
    <>
      <Card data-tour="analytics-campaign-funnel" className="min-w-0">
        <CardHeader
          title={
            <CardTitle
              icon={<Send aria-hidden className="size-4 text-fg-muted" />}
              hint="The same funnel for every campaign: sent, replies, how many were positive and negative, and the meetings booked from positive replies. Open a campaign for its steps and its reps."
            >
              Campaigns
            </CardTitle>
          }
        />
        <ul className="flex flex-wrap gap-2 px-4 pb-2">
          {rows.map((row) => (
            <li key={row.id}>
              <Button
                size="sm"
                variant="secondary"
                onClick={() => setPicked(row.id)}
              >
                {row.label}
              </Button>
            </li>
          ))}
        </ul>
        <FunnelTable
          rows={[...rows, data.total]}
          first="Campaign"
          columns={columns}
          empty="No campaign sent anything in this period"
        />
        <Honest note={data.note} />
      </Card>
      {sheet}
    </>
  );
}
