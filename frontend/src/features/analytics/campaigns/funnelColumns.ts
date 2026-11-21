import type { FunnelRow } from "@/shared/api/generated/model";
import { formatNumber } from "@/shared/lib/format";
import type { Column } from "../journey/NumberTable";

export type FunnelMeasure =
  | "sent"
  | "reached"
  | "active"
  | "replies"
  | "positive"
  | "negative"
  | "other"
  | "meetings"
  | "meetings_at_account";

/** What the list of people behind each number is called. */
export const TITLES: Record<FunnelMeasure, string> = {
  sent: "Sent to",
  reached: "People reached",
  active: "In the campaign now",
  replies: "Replied",
  positive: "Positive replies",
  negative: "Negative replies",
  other: "Other replies",
  meetings: "Meetings booked",
  meetings_at_account: "Meeting at their account",
};

/** A share with its base: "12% of 40". Under the minimum the rate says so rather than looking like a result. */
function rate(part: number, whole: number, min: number): string {
  if (!whole) return "";
  const text = `${Math.round((part / whole) * 100)}% of ${formatNumber(whole)}`;
  return whole < min ? `${text} · few` : text;
}

/** The No campaign row holds meetings no reply led to: it has no sends, reach or replies by definition, so those cells read "—", not 0. */
const none = (r: FunnelRow) => r.key === "no_campaign";

/** The funnel's columns, the same for every campaign, step, and rep with channel. A click opens the people the number counts; with nothing to open, the numbers are plain. */
export function funnelColumns(
  min: number,
  open?: (row: FunnelRow, measure: FunnelMeasure) => void,
): Column<FunnelRow>[] {
  const to = (measure: (row: FunnelRow) => FunnelMeasure) =>
    open ? (row: FunnelRow) => open(row, measure(row)) : undefined;
  return [
    {
      key: "sent",
      label: "Sent",
      hint: "Sent counts every kind of touch in the period: emails, calls made, LinkedIn requests and messages, WhatsApp, iMessage and video pitch. A to-do for the rep is not a touch. Open a row to see it by channel.",
      value: (r) => (none(r) ? null : r.sent),
      open: to(() => "sent"),
    },
    {
      key: "reached",
      label: "Reached",
      hint: "Different people touched in the period by any email, call or LinkedIn touch of the campaign.",
      value: (r) => (none(r) ? null : (r.reached ?? 0)),
      open: to(() => "reached"),
    },
    {
      key: "active",
      label: "In it now",
      hint: "People in the campaign right now (active or paused). Not a count for the period.",
      value: (r) => ("active" in r ? (r.active as number) : null),
      open: to(() => "active"),
    },
    {
      key: "replies",
      label: "Replies",
      hint: "People who answered in the period, each once per campaign: an email back, a LinkedIn reply or a connected call. The same answers as the Responded card. An accepted connection request is not a reply.",
      value: (r) => (none(r) ? null : r.replies),
      sub: (r) => (none(r) ? "" : rate(r.replies, r.sent, min)),
      open: to(() => "replies"),
    },
    {
      key: "positive",
      label: "Positive",
      hint: "Answers that read interested (the reply's own read, or a call that booked or asked for a follow-up), or that a rep tagged positive, or that ended in a booked meeting.",
      value: (r) => (none(r) ? null : r.positive),
      sub: (r) => rate(r.positive, r.replies, min),
      open: to(() => "positive"),
    },
    {
      key: "negative",
      label: "Negative",
      hint: "Replies a rep tagged Not interested, or that asked to stop.",
      value: (r) => (none(r) ? null : r.negative),
      sub: (r) => rate(r.negative, r.replies, min),
      open: to(() => "negative"),
    },
    {
      key: "other",
      label: "Other replies",
      hint: "Replies that are neither: out of office, not now, a question. Positive, negative and other add up to replies.",
      value: (r) => (none(r) ? null : r.other),
      open: to(() => "other"),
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
      open: to((r) => (r.meetings ? "meetings" : "meetings_at_account")),
    },
  ];
}
