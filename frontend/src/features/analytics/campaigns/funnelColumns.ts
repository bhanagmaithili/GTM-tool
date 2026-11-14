import type { FunnelRow } from "@/shared/api/generated/model";
import { formatNumber } from "@/shared/lib/format";
import type { Column } from "../journey/NumberTable";

export type FunnelMeasure =
  | "sent"
  | "replies"
  | "positive"
  | "negative"
  | "other"
  | "meetings"
  | "meetings_at_account";

/** A share with its base: "12% of 40". Under the minimum the rate says so rather than looking like a result. */
function rate(part: number, whole: number, min: number): string {
  if (!whole) return "";
  const text = `${Math.round((part / whole) * 100)}% of ${formatNumber(whole)}`;
  return whole < min ? `${text} · few` : text;
}

/** The funnel's columns, the same for every campaign, step, and rep with channel. A click opens the people the number counts. */
export function funnelColumns(
  min: number,
  open: (row: FunnelRow, measure: FunnelMeasure) => void,
): Column<FunnelRow>[] {
  return [
    {
      key: "sent",
      label: "Sent",
      hint: "Emails and LinkedIn messages sent in the period. Calls are in their own column.",
      value: (r) => r.sent,
      open: (r) => open(r, "sent"),
    },
    {
      key: "replies",
      label: "Replies",
      hint: "People who replied in the period, each once per campaign.",
      value: (r) => r.replies,
      sub: (r) => rate(r.replies, r.sent, min),
      open: (r) => open(r, "replies"),
    },
    {
      key: "positive",
      label: "Positive",
      hint: "Replies that read interested, or that a rep tagged positive, or that ended in a booked meeting.",
      value: (r) => r.positive,
      sub: (r) => rate(r.positive, r.replies, min),
      open: (r) => open(r, "positive"),
    },
    {
      key: "negative",
      label: "Negative",
      hint: "Replies a rep tagged Not interested, or that asked to stop.",
      value: (r) => r.negative,
      sub: (r) => rate(r.negative, r.replies, min),
      open: (r) => open(r, "negative"),
    },
    {
      key: "other",
      label: "Other replies",
      hint: "Replies that are neither: out of office, not now, a question. Positive, negative and other add up to replies.",
      value: (r) => r.other,
      open: (r) => open(r, "other"),
    },
    {
      key: "meetings",
      label: "Meetings",
      hint: "Positive replies whose person has a meeting booked within 60 days after the reply. The small line counts a meeting at their account that isn't with them.",
      value: (r) => r.meetings,
      sub: (r) =>
        r.meetings_at_account
          ? `+${formatNumber(r.meetings_at_account)} at their account`
          : rate(r.meetings, r.positive, min),
      open: (r) => open(r, r.meetings ? "meetings" : "meetings_at_account"),
    },
    {
      key: "calls",
      label: "Calls",
      hint: "Dials in the period and how many connected. A rep or step with no calls shows none, not a zero rate.",
      value: (r) => (r.uses_calls ? r.dials : "no calls"),
      sub: (r) =>
        r.uses_calls ? `${formatNumber(r.connected)} connected` : "",
      noTotal: true,
    },
  ];
}
