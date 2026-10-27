import type { RepActivity } from "@/shared/api/legacyDashboard";
import type { ActivityMetric } from "@/shared/api/legacyDrilldowns";
import { formatNumber } from "@/shared/lib/format";
import { Tooltip } from "@/shared/ui";

export type BookedChannel = "Email" | "LinkedIn" | "Call";

interface Line {
  label: string;
  value: number;
  hint?: string;
  onOpen?: () => void;
}

const pct = (part: number, whole: number) => (whole ? `${Math.round((part / whole) * 100)}%` : "—");

function Count({ value, onOpen }: { value: number; onOpen?: () => void }) {
  return onOpen && value ? (
    <button type="button" onClick={onOpen} className="font-medium text-fg tabular-nums hover:underline">
      {formatNumber(value)}
    </button>
  ) : (
    <span className="font-medium text-fg tabular-nums">{formatNumber(value)}</span>
  );
}

function Channel({ title, total, rate, onTotal, lines }: { title: string; total: number; rate: string; onTotal: () => void; lines: Line[] }) {
  return (
    <div className="rounded-lg border border-line bg-surface p-3.5">
      <div className="flex items-baseline justify-between gap-2">
        <span className="text-xs text-fg-muted">{title}</span>
        <span className="text-xs text-fg-muted">{rate}</span>
      </div>
      <div className="mt-1 text-2xl font-semibold tracking-tight">
        <Count value={total} onOpen={onTotal} />
      </div>
      <dl className="mt-2 flex flex-col gap-1 text-sm">
        {lines.map((line) => (
          <div key={line.label} className="flex items-center justify-between gap-3">
            <dt className="text-fg-muted">
              {line.hint ? <Tooltip content={line.hint}>{<span className="underline decoration-dotted underline-offset-2">{line.label}</span>}</Tooltip> : line.label}
            </dt>
            <dd>
              <Count value={line.value} onOpen={line.onOpen} />
            </dd>
          </div>
        ))}
      </dl>
    </div>
  );
}

interface Props {
  totals: RepActivity;
  onMetric: (metric: ActivityMetric, title: string) => void;
  onBooked: (channel: BookedChannel) => void;
}

/** What one rep put in, channel by channel: volume, how it landed, how deep they went, and the meetings it booked. */
export function RepChannels({ totals: t, onMetric, onBooked }: Props) {
  return (
    <div className="grid gap-3 md:grid-cols-3">
      <Channel
        title="Calls"
        total={t.calls}
        rate={`${pct(t.connected_calls, t.calls)} connected`}
        onTotal={() => onMetric("calls", "Calls")}
        lines={[
          { label: "Connected", value: t.connected_calls, onOpen: () => onMetric("connected_calls", "Connected calls") },
          { label: "Live conversations", value: t.live_calls, hint: "Calls the prospect answered", onOpen: () => onMetric("live_calls", "Live conversations") },
          { label: "First attempts", value: t.call_first_attempt, hint: "The first call to each contact in the period" },
          { label: "Follow-up attempts", value: t.call_second_plus, hint: "Second and later calls to the same contact" },
          { label: "Meetings booked", value: t.call_meeting_booked, hint: "Deals whose demo this rep booked on a call", onOpen: () => onBooked("Call") },
        ]}
      />
      <Channel
        title="Emails"
        total={t.emails}
        rate={`${pct(t.email_replies, t.emails)} replied`}
        onTotal={() => onMetric("emails", "Emails sent")}
        lines={[
          { label: "Manual", value: t.manual_emails, onOpen: () => onMetric("manual_emails", "Manual emails") },
          { label: "Instantly", value: t.instantly_emails, onOpen: () => onMetric("instantly_emails", "Instantly emails") },
          { label: "Replies", value: t.email_replies, onOpen: () => onMetric("email_replies", "Replies") },
          { label: "Opens", value: t.email_opens, hint: "Open events, not people: one person opening twice counts twice" },
          { label: "First emails", value: t.email_first_attempt, hint: "The first email to each contact in the period" },
          { label: "Third email reached", value: t.email_min_3_attempts, hint: "Contacts who got their third email in the period" },
          { label: "Meetings booked", value: t.email_meeting_booked, hint: "New deals booked from email this period, as AE or SDR", onOpen: () => onBooked("Email") },
        ]}
      />
      <Channel
        title="LinkedIn"
        total={t.linkedin_reachouts}
        rate={`${pct(t.linkedin_accepted, t.linkedin_reachouts)} accepted`}
        onTotal={() => onMetric("linkedin_reachouts", "LinkedIn touches")}
        lines={[
          { label: "Connection requests", value: t.linkedin_connection_requested },
          { label: "Accepted", value: t.linkedin_accepted },
          { label: "Intro messages", value: t.linkedin_intro_msg },
          { label: "Follow-ups", value: t.linkedin_followup_msg },
          { label: "Meetings booked", value: t.linkedin_meeting_booked, hint: "New deals booked from LinkedIn this period, as AE or SDR", onOpen: () => onBooked("LinkedIn") },
        ]}
      />
    </div>
  );
}
