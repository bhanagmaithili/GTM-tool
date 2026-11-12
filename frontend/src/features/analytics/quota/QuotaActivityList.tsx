import { useActivityRows } from "@/shared/api/generated/plan/plan";
import type { ActivityRowsKind } from "@/shared/api/generated/model";
import { formatNumber, formatStoredTime } from "@/shared/lib/format";
import { Card, CardBody, CardHeader, EmptyState, ErrorState, Skeleton, Tag } from "@/shared/ui";

const KIND_LABEL: Record<ActivityRowsKind, string> = { dials: "Dials", touches: "Touches", emails: "Emails sent", linkedin: "LinkedIn and WhatsApp touches" };
const CHANNEL_LABEL: Record<string, string> = { email: "Email", call: "Call", linkedin: "LinkedIn", whatsapp: "WhatsApp" };
const CHANNEL_COLOR: Record<string, "blue" | "green" | "gray"> = { email: "blue", call: "green" };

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
  const { data, isLoading, isError } = useActivityRows(userId, { kind, period, on });
  const heading = [KIND_LABEL[kind], name, periodLabel].filter(Boolean).join(" · ");
  const shown = data?.items.length ?? 0;
  return (
    <Card>
      <CardHeader title={data ? `${heading}: ${formatNumber(data.total)}` : heading} />
      <CardBody className="flex flex-col gap-2">
        {isLoading ? <Skeleton className="h-24 w-full" /> : null}
        {isError ? <ErrorState title="Couldn't load this list" description="Try again in a moment." /> : null}
        {data && data.total === 0 ? <EmptyState title="Nothing counted" description="No activity is counted here for this period." /> : null}
        {data && data.total > 0 ? (
          <>
            <ul className="divide-y divide-line">
              {data.items.map((item, i) => (
                <li key={`${item.at}-${i}`} className="grid grid-cols-[7.5rem_5.5rem_1fr] items-start gap-x-3 gap-y-0.5 py-2 text-sm">
                  <span className="text-xs text-fg-muted tabular-nums">{formatStoredTime(item.at) ?? item.at}</span>
                  <Tag color={CHANNEL_COLOR[item.channel] ?? "gray"}>{CHANNEL_LABEL[item.channel] ?? item.channel}</Tag>
                  <div className="min-w-0">
                    <div className="truncate text-fg">{[item.person, item.account].filter(Boolean).join(" · ") || "No person or account on file"}</div>
                    {item.subject ? <div className="truncate text-xs text-fg-muted">{item.subject}</div> : null}
                    {item.outcome ? <div className="text-xs text-fg-subtle">{item.outcome.replace(/_/g, " ")}</div> : null}
                  </div>
                </li>
              ))}
            </ul>
            {data.total > shown ? <p className="text-xs text-fg-subtle">{`Showing the latest ${formatNumber(shown)} of ${formatNumber(data.total)}.`}</p> : null}
          </>
        ) : null}
      </CardBody>
    </Card>
  );
}
