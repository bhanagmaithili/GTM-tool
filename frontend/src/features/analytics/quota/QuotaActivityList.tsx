import { useState } from "react";

import { useActivityRows } from "@/shared/api/generated/plan/plan";
import type { ActivityRowsKind } from "@/shared/api/generated/model";
import { cn } from "@/shared/lib/cn";
import { formatNumber } from "@/shared/lib/format";
import { Card, CardBody, CardHeader } from "@/shared/ui";
import { ActivityRowsList, PAGE, useActivityQuery, type ActivityChannel } from "../ActivityRowsList";

const KIND_LABEL: Record<ActivityRowsKind, string> = {
  dials: "Dials", connected_calls: "Connected calls", touches: "Touches", emails: "Emails sent", linkedin: "LinkedIn connects and messages", responded: "People who answered", email_replies: "Email replies", linkedin_replies: "LinkedIn replies",
};
const WAYS: ActivityRowsKind[] = ["responded", "connected_calls", "email_replies", "linkedin_replies"];
const chip = (on: boolean) => cn("rounded-full border px-3 py-1 text-xs", on ? "border-fg bg-fg text-bg" : "border-line text-fg-muted hover:text-fg");

interface Props {
  userId: string;
  kind: ActivityRowsKind;
  period: "month" | "quarter";
  /** A day in the period, as the card was loaded with. */
  on?: string;
  /** For the heading: whose figure, and which month or quarter ("Bhavya", "Q3 FY26"). */
  name?: string;
  periodLabel?: string;
}

function channelsOf(kind: ActivityRowsKind): ActivityChannel[] {
  if (kind === "touches") return ["email", "linkedin", "call", "other"];
  if (kind === "emails" || kind === "email_replies") return ["email"];
  if (kind === "dials" || kind === "connected_calls") return ["call"];
  if (kind === "responded") return ["email", "linkedin", "call"];
  return ["linkedin"];
}

/** Exactly what one Quota figure counts: the list and the figure come from the Activity tab's own pass, so the heading's total is the card's number and the Activity tab's. A line with text opens to show it. */
export function QuotaActivityList({ userId, kind: first, period, on, name, periodLabel }: Props) {
  const controls = useActivityQuery();
  const [kind, setKind] = useState<ActivityRowsKind>(first);
  const [tone, setTone] = useState<"positive" | "negative" | undefined>(undefined);
  const answers = WAYS.includes(first);
  const { data, isLoading, isError } = useActivityRows(userId, { kind, period, on, ...(tone && kind !== "connected_calls" ? { tone } : {}), q: controls.query.q || undefined, channel: controls.query.channel || undefined, offset: controls.query.offset, limit: PAGE });
  const heading = [KIND_LABEL[kind], name, periodLabel].filter(Boolean).join(" · ");
  return (
    <Card>
      <CardHeader title={data ? `${heading}: ${formatNumber(data.all_total)}` : heading} />
      <CardBody>
        {answers ? (
          <div className="mb-3 flex flex-col gap-2">
            <div className="flex flex-wrap gap-2" role="group" aria-label="How they answered">
              {WAYS.map((way) => (
                <button key={way} type="button" className={chip(way === kind)} onClick={() => { setKind(way); if (way === "connected_calls") setTone(undefined); }}>
                  {way === "responded" ? "Everyone who answered" : KIND_LABEL[way]}
                </button>
              ))}
            </div>
            {kind !== "connected_calls" ? (
              <div className="flex flex-wrap gap-2" role="group" aria-label="Their latest outcome">
                <button type="button" className={chip(!tone)} onClick={() => setTone(undefined)}>All outcomes</button>
                <button type="button" className={chip(tone === "positive")} onClick={() => setTone("positive")}>Positive</button>
                <button type="button" className={chip(tone === "negative")} onClick={() => setTone("negative")}>Negative</button>
              </div>
            ) : null}
          </div>
        ) : null}
        <ActivityRowsList data={data} isLoading={isLoading} isError={isError} controls={controls} channels={channelsOf(kind)} />
      </CardBody>
    </Card>
  );
}
