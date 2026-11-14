import { ChevronLeft, Send } from "lucide-react";

import { useGetAnalyticsCampaignDetail } from "@/shared/api/generated/analytics/analytics";
import type { FunnelNote, FunnelRow } from "@/shared/api/generated/model";
import { formatNumber } from "@/shared/lib/format";
import { Button, Card, CardHeader, ErrorState, Skeleton } from "@/shared/ui";
import { CardTitle } from "../journey/CardTitle";
import { v2Params, type AnalyticsScope } from "../useAnalyticsScope";
import { FunnelTable } from "./FunnelTable";
import { funnelColumns, TITLES, type FunnelMeasure } from "./funnelColumns";
import type { PeopleDrill } from "./PeopleSheet";
import { parentOf, type Breakups } from "./useBreakups";

/** What the numbers can and can't say: how many replies were read, and when a rate is too thin to trust. */
export function Honest({ note }: { note: FunnelNote }) {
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

const named = (row: FunnelRow) =>
  row.label + (row.detail ? ` · ${row.detail}` : "");

/** One campaign: the funnel by step, each step opening by channel then rep, and by rep with channel. */
export function CampaignDetail({
  id,
  scope,
  back,
  open,
  breakups,
}: {
  id: string;
  scope: AnalyticsScope;
  back: () => void;
  open: (drill: PeopleDrill) => void;
  breakups: Breakups;
}) {
  const { data, isLoading, error } = useGetAnalyticsCampaignDetail(
    id,
    v2Params(scope),
  );
  if (isLoading) return <Skeleton className="h-64" />;
  if (error || !data) return <ErrorState title="Couldn't load this campaign" />;
  const people = (measure: FunnelMeasure, rowKey: string, rowLabel: string) =>
    open({
      sequenceId: id,
      campaign: data.name,
      measure,
      rowKey,
      rowLabel,
      title: TITLES[measure],
    });
  const columns = () =>
    funnelColumns(data.note.min_for_a_rate, (row, measure) =>
      people(measure, row.key, named(row)),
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
              hint="Each step of the campaign. A reply counts at the last step sent before it. Open a step to see it by channel, then by rep."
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
          breakup={{
            state: breakups,
            parent: (row) => parentOf(id, row.key),
            min: data.note.min_for_a_rate,
            drill: (row) => (line, label, measure) =>
              people(measure, line.key, `${named(row)} · ${label}`),
          }}
        />
        <Honest note={data.note} />
      </Card>
      <Card className="min-w-0">
        <CardHeader
          title={
            <CardTitle
              icon={<Send aria-hidden className="size-4 text-fg-muted" />}
              hint="Who sent and on which channel."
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
