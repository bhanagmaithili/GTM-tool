import { ExternalLink } from "lucide-react";
import { useState, type ReactNode } from "react";
import { Link } from "react-router-dom";

import { EngagementPanel } from "@/features/engagement/EngagementPanel";
import { useGetAccount } from "@/shared/api/generated/accounts/accounts";
import { useGetProspectEngagement } from "@/shared/api/generated/prospects/prospects";
import type { ProspectDetail, ProspectOptions } from "@/shared/api/generated/model";
import { cn } from "@/shared/lib/cn";
import { formatDate, formatDateTime, formatNumber, formatRelative } from "@/shared/lib/format";
import { labelOf } from "@/shared/lib/picklists";
import { Button } from "@/shared/ui";
import { EMAIL_ELSEWHERE, emailState, roleOf } from "./agentFields";
import { OverviewSection as Section } from "./OverviewSection";
import { OptionTag } from "./ProspectCells";
import { BuyingRoleTag } from "./ProspectFlags";
import { ProspectIntelPanel } from "./ProspectIntelPanel";

function Highlight({ label, children, hint, tone }: { label: string; children: ReactNode; hint?: string; tone?: "danger" }) {
  return (
    <div className="rounded-lg border border-line px-3.5 py-3">
      <span className="text-xs text-fg-muted">{label}</span>
      <span className={cn("mt-1 block text-lg font-semibold tracking-tight tabular-nums", tone === "danger" ? "text-danger" : "text-fg")}>{children}</span>
      {hint ? <span className="mt-0.5 block truncate text-xs text-fg-subtle">{hint}</span> : null}
    </div>
  );
}

/** The old call prep and the account's old brief: written before the agents, by old research, so they're kept and labelled. */
function OlderResearch({ prospect: p, accountHref }: { prospect: ProspectDetail; accountHref: string | null }) {
  const account = useGetAccount(p.account?.id ?? "", { query: { enabled: Boolean(p.account) } });
  const a = account.data;
  const parts = a
    ? [
        { label: "Thesis", text: a.account_thesis },
        { label: "Why now", text: a.why_now },
        { label: "Beacon angle", text: a.beacon_angle },
      ].filter((part) => part.text?.trim())
    : [];
  const hasPrep = Boolean(p.conversation_starter?.trim() || p.talking_points.length || p.personalization_notes?.trim());
  if (!hasPrep && !parts.length) return null;
  return (
    <Section title="Older research">
      <div className="flex flex-col gap-3 rounded-lg border border-line-subtle px-3.5 py-3 text-sm">
        <p className="text-xs text-fg-subtle">Written before the new agents, so it may be out of date. Check it before you use it.</p>
        {p.conversation_starter?.trim() ? <blockquote className="border-l-2 border-line pl-3 text-fg-muted">{p.conversation_starter}</blockquote> : null}
        {p.talking_points.length ? (
          <ul className="list-disc space-y-1 pl-5 text-fg-muted marker:text-fg-subtle">
            {p.talking_points.slice(0, 6).map((point) => (
              <li key={point}>{point}</li>
            ))}
          </ul>
        ) : null}
        {p.personalization_notes?.trim() ? <p className="whitespace-pre-line text-fg-muted">{p.personalization_notes}</p> : null}
        {parts.length ? (
          <dl className="flex flex-col gap-2">
            {parts.map((part) => (
              <div key={part.label}>
                <dt className="text-xs text-fg-subtle">{part.label}</dt>
                <dd className="whitespace-pre-line text-fg-muted">{part.text}</dd>
              </div>
            ))}
          </dl>
        ) : null}
        {accountHref ? (
          <Link to={accountHref} className="text-xs font-medium text-accent hover:underline">
            Open the account
          </Link>
        ) : null}
      </div>
    </Section>
  );
}

/** Why prospecting picked them, or that it hasn't looked yet. A role from the title rule has no reason behind it. */
function WhyThisPerson({ prospect: p }: { prospect: ProspectDetail }) {
  return (
    <Section title="Why this person">
      <div className="flex flex-col gap-1.5 text-sm">
        <div className="flex flex-wrap items-center gap-1.5">
          <BuyingRoleTag value={p.buying_role} />
          {p.persona_match === "core" ? <span className="text-xs text-fg-subtle">Core role</span> : p.persona_match === "adjacent" ? <span className="text-xs text-fg-subtle">Adjacent role</span> : null}
          {p.rank ? <span className="text-xs text-fg-subtle">Ranked {p.rank} at the account</span> : null}
          {p.role_verified_at ? <span className="text-xs text-fg-subtle">Role checked {formatRelative(p.role_verified_at)}</span> : null}
        </div>
        {p.why_this_person?.trim() ? (
          <p className="whitespace-pre-line text-fg">{p.why_this_person}</p>
        ) : (
          <p className="text-fg-subtle">
            {p.prospected_at
              ? `The Prospecting Agent checked their details on ${formatDate(p.prospected_at)}. It only gives a reason for people it finds itself.`
              : roleOf(p.buying_role)
                ? "The role comes from their title. The Prospecting Agent hasn't looked at them yet."
                : "The Prospecting Agent hasn't looked at them yet."}
          </p>
        )}
        {p.evidence_url ? (
          <a href={p.evidence_url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 self-start text-xs font-medium text-accent hover:underline">
            See the evidence <ExternalLink aria-hidden className="size-3" />
          </a>
        ) : null}
      </div>
    </Section>
  );
}

interface Props {
  prospect: ProspectDetail;
  options: ProspectOptions | undefined;
  accountHref: string | null;
  now: Date;
}

/** At a glance, then everything needed for the next call: prep, the account's story and past notes. */
function ProspectEngagement({ prospectId, now }: { prospectId: string; now: Date }) {
  const engagement = useGetProspectEngagement(prospectId);
  return <EngagementPanel detail={engagement.data} loading={engagement.isLoading} scope="prospect" now={now} />;
}

export function ProspectOverview({ prospect: p, options, accountHref, now }: Props) {
  const [allNotes, setAllNotes] = useState(false);
  const overdue = Boolean(p.next_followup_at && new Date(p.next_followup_at) < now);
  const notes = allNotes ? p.notes : p.notes.slice(0, 3);
  const email = emailState(p);
  const elsewhere = p.left_company_suspected || p.email_status === EMAIL_ELSEWHERE;

  return (
    <div className="flex flex-col gap-6 py-5">
      <div className="grid grid-cols-2 gap-2.5 xl:grid-cols-4">
        <Highlight label="Calls" hint={p.call_disposition ? `Since the SDR took over · Last: ${labelOf(options?.call_outcomes, p.call_disposition)}` : "Since the SDR took over"}>
          {formatNumber(p.calls)}
        </Highlight>
        <Highlight label="Next follow-up" hint={p.next_followup_at ? formatDateTime(p.next_followup_at) : "None scheduled"} tone={overdue ? "danger" : undefined}>
          {p.next_followup_at ? formatRelative(p.next_followup_at, now) : "—"}
        </Highlight>
        <Highlight label="Last touch" hint="Call, email or LinkedIn">
          {p.last_touch_at ? formatRelative(p.last_touch_at, now) : "Never"}
        </Highlight>
        {/* Not opens: mail apps and link scanners open everything, so an open says little. This is the rule campaigns send by. */}
        <Highlight label="Email" hint={email.hint} tone={p.email && !email.sendable ? "danger" : undefined}>
          {email.label}
        </Highlight>
      </div>

      {p.do_not_contact ? (
        <div className="rounded-lg border border-danger bg-danger-soft px-3.5 py-2.5 text-sm text-fg">
          <span className="font-medium">Do not contact.</span> {p.do_not_contact_reason ?? "Don't call or email them."}
        </div>
      ) : null}

      {elsewhere ? (
        <div className="rounded-lg border border-warning bg-warning-soft px-3.5 py-2.5 text-sm text-fg">
          <span className="font-medium">They may have left.</span> Prospecting found their email at another company{p.email_other_company ? ` (${p.email_other_company})` : ""}, so campaigns won't email them. Check before you reach out.
        </div>
      ) : null}

      {p.status_reason?.trim() ? (
        <div className="flex items-start gap-2 rounded-lg border border-line bg-surface-raised px-3.5 py-2.5 text-sm">
          <OptionTag options={options?.statuses} value={p.status} dot />
          <span className="text-fg">{p.status_reason}</span>
        </div>
      ) : null}

      <WhyThisPerson prospect={p} />

      <ProspectEngagement prospectId={p.id} now={now} />

      <ProspectIntelPanel prospectId={p.id} now={now} />

      {p.notes.length ? (
        <Section
          title={`Notes · ${p.notes.length}`}
          action={
            p.notes.length > 3 ? (
              <Button size="xs" variant="ghost" onClick={() => setAllNotes(!allNotes)}>
                {allNotes ? "Show fewer" : "Show all"}
              </Button>
            ) : undefined
          }
        >
          <ul className="flex flex-col gap-2">
            {notes.map((note, index) => (
              <li key={`${note.at}-${index}`} className="rounded-lg bg-surface-raised px-3 py-2 text-sm">
                <p className="whitespace-pre-line text-fg">{note.body}</p>
                <p className="mt-1 text-xs text-fg-subtle">
                  {note.author ?? "The system"}
                  {note.at ? ` · ${formatRelative(note.at, now)}` : ""}
                </p>
              </li>
            ))}
          </ul>
        </Section>
      ) : null}

      <OlderResearch prospect={p} accountHref={accountHref} />
    </div>
  );
}
