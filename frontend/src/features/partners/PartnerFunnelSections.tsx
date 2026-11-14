import { CampaignsTab } from "@/features/analytics/campaigns/CampaignsTab";
import { StatTile } from "@/features/analytics/charts/StatTile";
import type {
  AccountsSection,
  Count,
  MeetingsSection,
  OutreachLine,
  OutreachSection,
  ProspectingSection,
} from "@/shared/api/generated/model";
import { n } from "./partnerNumber";
import { Section, Tiles } from "./PartnerSection";

const WORDS: Record<string, string> = {
  active: "Active",
  not_a_fit: "Not a fit",
  dnd: "Do not contact",
};

function Split({
  title,
  rows,
  words,
}: {
  title: string;
  rows: Count[];
  words?: Record<string, string>;
}) {
  if (!rows.length) return null;
  return (
    <div>
      <h4 className="mb-1 text-xs font-semibold tracking-wide text-fg-muted uppercase">
        {title}
      </h4>
      <ul className="flex flex-wrap gap-x-4 gap-y-1 text-sm tabular-nums">
        {rows.map((row) => (
          <li key={row.key}>
            <span className="font-sans">{words?.[row.key] ?? row.label}</span>{" "}
            <span className="font-semibold">{n(row.count)}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

export function Accounts({ data }: { data: AccountsSection }) {
  return (
    <Section
      title="Accounts"
      tour="partner-analytics-accounts"
      note="Partner accounts: the partners your team works. Each partner AE and SDR is the one set on the partner account, not the Sales owner."
    >
      <Tiles>
        <StatTile
          label="Partner accounts"
          value={n(data.total)}
          detail={`${n(data.added)} added in this window`}
        />
        <StatTile
          label="With an open deal"
          value={n(data.with_open_deal)}
          hint="Accounts with at least one open partner deal."
        />
        <StatTile
          label="No AE yet"
          value={n(data.without_ae)}
          tone={data.without_ae ? "warn" : "default"}
        />
        <StatTile
          label="No SDR yet"
          value={n(data.without_sdr)}
          tone={data.without_sdr ? "warn" : "default"}
        />
      </Tiles>
      <Split title="Status" rows={data.by_status} words={WORDS} />
      <Split title="Tier" rows={data.by_tier} />
      <Split title="Partner AE" rows={data.by_ae} />
      <Split title="Partner SDR" rows={data.by_sdr} />
    </Section>
  );
}

export function Prospecting({ data }: { data: ProspectingSection }) {
  return (
    <Section
      title="Prospecting"
      tour="partner-analytics-prospecting"
      note="The people at partner accounts. Found, waiting, approved and rejected count the people found in this window as they stand today."
    >
      <Tiles>
        <StatTile
          label="People found"
          value={n(data.found)}
          detail={`${n(data.people)} at partner accounts now`}
        />
        <StatTile
          label="Waiting for review"
          value={n(data.found_waiting)}
          hint="Found in this window and not decided yet."
        />
        <StatTile
          label="Approved"
          value={n(data.found_approved)}
          hint="Found in this window and approved for campaigns."
        />
        <StatTile label="Rejected" value={n(data.found_rejected)} />
      </Tiles>
      <p className="text-xs text-fg-muted">
        {n(data.accounts_with_people)} accounts have people,{" "}
        {n(data.accounts_without_people)} have none yet. Reachable now:{" "}
        {n(data.with_email)} with an email, {n(data.with_phone)} with a phone,{" "}
        {n(data.with_linkedin)} with LinkedIn. {n(data.do_not_contact)} marked
        do not contact.
      </p>
    </Section>
  );
}

function OutreachTable({
  rows,
  first,
}: {
  rows: OutreachLine[];
  first: string;
}) {
  if (!rows.length)
    return (
      <p className="text-sm text-fg-muted">Nothing sent in this window.</p>
    );
  return (
    <table className="w-full text-sm">
      <thead className="text-left text-xs text-fg-muted">
        <tr>
          <th className="py-1 font-normal">{first}</th>
          {[
            "Sent",
            "Replies",
            "Positive",
            "Negative",
            "Calls",
            "Connected",
          ].map((head) => (
            <th key={head} className="py-1 text-right font-normal">
              {head}
            </th>
          ))}
        </tr>
      </thead>
      <tbody className="divide-y divide-line-subtle tabular-nums">
        {rows.map((row) => (
          <tr key={row.key}>
            <td className="py-1.5 font-sans">{row.label}</td>
            <td className="py-1.5 text-right">{n(row.sent)}</td>
            <td className="py-1.5 text-right">{n(row.replies)}</td>
            <td className="py-1.5 text-right">{n(row.positive)}</td>
            <td className="py-1.5 text-right">{n(row.negative)}</td>
            <td className="py-1.5 text-right">{n(row.dials)}</td>
            <td className="py-1.5 text-right">{n(row.connected)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

export function Outreach({
  data,
  windowDays,
}: {
  data: OutreachSection;
  windowDays: number;
}) {
  return (
    <Section
      title="Outreach"
      tour="partner-analytics-outreach"
      note="What Partnerships' campaigns sent and what came back. Calls are the call steps of campaigns; calls logged by hand are not split by workspace and are not counted here."
    >
      <Tiles>
        <StatTile
          label="Sent"
          value={n(data.total.sent)}
          detail={`${n(data.campaigns)} campaigns`}
        />
        <StatTile
          label="Replies"
          value={n(data.total.replies)}
          detail={`${n(data.total.positive)} positive`}
        />
        <StatTile
          label="Calls"
          value={n(data.total.dials)}
          detail={`${n(data.total.connected)} connected`}
        />
        <StatTile label="Negative" value={n(data.total.negative)} />
      </Tiles>
      <OutreachTable rows={data.by_channel} first="Channel" />
      <OutreachTable rows={data.by_rep} first="Rep" />
      <div data-tour="partner-analytics-campaigns">
        <CampaignsTab
          scope={{ windowDays, from: "", to: "", reps: [], geo: [] }}
        />
      </div>
    </Section>
  );
}

export function Meetings({ data }: { data: MeetingsSection }) {
  return (
    <Section
      title="Meetings"
      tour="partner-analytics-meetings"
      note="Calendar meetings with partners, not cancelled and not internal. A meeting counts for the deal's AE, else the partner account's AE, else it shows as Unassigned."
    >
      <Tiles>
        <StatTile
          label="Meetings"
          value={n(data.booked)}
          detail="scheduled in this window"
        />
        <StatTile label="Held" value={n(data.held)} />
        <StatTile
          label="No-shows"
          value={n(data.no_show)}
          tone={data.no_show ? "warn" : "default"}
        />
        <StatTile label="Coming up" value={n(data.upcoming)} />
      </Tiles>
      {data.by_ae.length ? (
        <table className="w-full text-sm">
          <thead className="text-left text-xs text-fg-muted">
            <tr>
              <th className="py-1 font-normal">AE</th>
              {["Meetings", "Held", "No-shows", "Coming up"].map((head) => (
                <th key={head} className="py-1 text-right font-normal">
                  {head}
                </th>
              ))}
            </tr>
          </thead>
          <tbody className="divide-y divide-line-subtle tabular-nums">
            {data.by_ae.map((row) => (
              <tr key={row.key}>
                <td className="py-1.5 font-sans">{row.label}</td>
                <td className="py-1.5 text-right">{n(row.booked)}</td>
                <td className="py-1.5 text-right">{n(row.held)}</td>
                <td className="py-1.5 text-right">{n(row.no_show)}</td>
                <td className="py-1.5 text-right">{n(row.upcoming)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : (
        <p className="text-sm text-fg-muted">
          No partner meetings in this window.
        </p>
      )}
    </Section>
  );
}

