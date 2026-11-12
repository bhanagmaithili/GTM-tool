import { useActivityRows } from "@/shared/api/generated/plan/plan";
import type { ActivityRowsKind } from "@/shared/api/generated/model";
import { formatNumber } from "@/shared/lib/format";
import { Card, CardBody, CardHeader } from "@/shared/ui";
import { ActivityRowsList, PAGE, useActivityQuery, type ActivityChannel } from "../ActivityRowsList";

const KIND_LABEL: Record<ActivityRowsKind, string> = { dials: "Dials", touches: "Touches", emails: "Emails sent", linkedin: "LinkedIn touches" };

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

/** Exactly what one Quota figure counts: the list and the figure come from the same server code, so the heading's total is the card's number. */
export function QuotaActivityList({ userId, kind, period, on, name, periodLabel }: Props) {
  const controls = useActivityQuery();
  const { data, isLoading, isError } = useActivityRows(userId, { kind, period, on, q: controls.query.q || undefined, channel: controls.query.channel || undefined, offset: controls.query.offset, limit: PAGE });
  const heading = [KIND_LABEL[kind], name, periodLabel].filter(Boolean).join(" · ");
  const channels: ActivityChannel[] = kind === "touches" ? ["email", "linkedin", "call", "other"] : kind === "emails" ? ["email"] : kind === "dials" ? ["call"] : ["linkedin"];
  return (
    <Card>
      <CardHeader title={data ? `${heading}: ${formatNumber(data.all_total)}` : heading} />
      <CardBody>
        <ActivityRowsList data={data} isLoading={isLoading} isError={isError} controls={controls} channels={channels} />
      </CardBody>
    </Card>
  );
}
