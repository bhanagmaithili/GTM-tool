import { useState, type ReactNode } from "react";
import { Link } from "react-router-dom";

import { EngagementPanel } from "@/features/engagement/EngagementPanel";
import { useGetAccount } from "@/shared/api/generated/accounts/accounts";
import { useGetProspectEngagement } from "@/shared/api/generated/prospects/prospects";
import type { ProspectDetail, ProspectOptions } from "@/shared/api/generated/model";
import { cn } from "@/shared/lib/cn";
import { formatDateTime, formatNumber, formatRelative } from "@/shared/lib/format";
import { labelOf } from "@/shared/lib/picklists";
import { Button, Skeleton } from "@/shared/ui";
import { OptionTag } from "./ProspectCells";

function Highlight({ label, children, hint, tone }: { label: string; children: ReactNode; hint?: string; tone?: "danger" }) {
  return (
    <div className="rounded-lg border border-line px-3.5 py-3">
      <span className="text-xs text-fg-muted">{label}</span>
      <span className={cn("mt-1 block text-lg font-semibold tracking-tight tabular-nums", tone === "danger" ? "text-danger" : "text-fg")}>{children}</span>
      {hint ? <span className="mt-0.5 block truncate text-xs text-fg-subtle">{hint}</span> : null}
    </div>
  );
}

function Section({ title, action, children }: { title: string; action?: ReactNode; children: ReactNode }) {
  return (
    <section>
      <div className="mb-1.5 flex items-baseline justify-between gap-2">
        <h3 className="text-xs font-medium text-fg-muted">{title}</h3>
        {action}
      </div>
      {children}
    </section>
  );
}

/** The account's brief, so the rep has the "why us, why now" before dialling. */
function AccountBrief({ accountId, href }: { accountId: string; href: string | null }) {
  const account = useGetAccount(accountId);
  if (account.isLoading) return <Skeleton className="h-20" />;
  const a = account.data;
  const parts = a
    ? [
        { label: "Thesis", text: a.account_thesis },
        { label: "Why now", text: a.why_now },
        { label: "Beacon angle", text: a.beacon_angle },
      ].filter((part) => part.text?.trim())
    : [];
  if (!parts.length) return <p className="text-sm text-fg-subtle">The account has no brief yet. Its AE or SDR can add one on the account.</p>;
  return (
    <dl className="flex flex-col gap-2 rounded-lg bg-surface-raised px-3.5 py-3 text-sm">
      {parts.map((part) => (
        <div key={part.label}>
          <dt className="text-xs text-fg-muted">{part.label}</dt>
          <dd className="whitespace-pre-line text-fg">{part.text}</dd>
        </div>
      ))}
      {href ? (
        <Link to={href} className="text-xs font-medium text-accent hover:underline">
          Open the account
        </Link>
      ) : null}
    </dl>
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
  const hasPrep = Boolean(p.conversation_starter?.trim() || p.talking_points.length || p.personalization_notes?.trim());

  return (
    <div className="flex flex-col gap-6 py-5">
      <div className="grid grid-cols-2 gap-2.5 xl:grid-cols-4">
        <Highlight label="Calls" hint={p.call_disposition ? `Last: ${labelOf(options?.call_outcomes, p.call_disposition)}` : "Since the SDR took over"}>
          {formatNumber(p.calls)}
        </Highlight>
        <Highlight label="Next follow-up" hint={p.next_followup_at ? formatDateTime(p.next_followup_at) : "None scheduled"} tone={overdue ? "danger" : undefined}>
          {p.next_followup_at ? formatRelative(p.next_followup_at, now) : "—"}
        </Highlight>
        <Highlight label="Last touch" hint="Call, email or LinkedIn">
          {p.last_touch_at ? formatRelative(p.last_touch_at, now) : "Never"}
        </Highlight>
        {/* Not opens: mail apps and link scanners open everything, so an open says little. A verified address bounces less. */}
        <Highlight label="Email" hint={!p.email ? "No address yet" : p.email_verified ? "Verified: safe to send" : "Not verified: it may bounce"}>
          {!p.email ? "None" : p.email_verified ? "Verified" : "Not verified"}
        </Highlight>
      </div>

      {p.status_reason?.trim() ? (
        <div className="flex items-start gap-2 rounded-lg border border-line bg-surface-raised px-3.5 py-2.5 text-sm">
          <OptionTag options={options?.statuses} value={p.status} dot />
          <span className="text-fg">{p.status_reason}</span>
        </div>
      ) : null}

      <ProspectEngagement prospectId={p.id} now={now} />

      <Section title="Call prep">
        {hasPrep ? (
          <div className="flex flex-col gap-3 text-sm">
            {p.conversation_starter?.trim() ? (
              <blockquote className="border-l-2 border-accent pl-3 text-fg">{p.conversation_starter}</blockquote>
            ) : null}
            {p.talking_points.length ? (
              <ul className="list-disc space-y-1 pl-5 text-fg marker:text-fg-subtle">
                {p.talking_points.slice(0, 6).map((point) => (
                  <li key={point}>{point}</li>
                ))}
              </ul>
            ) : null}
            {p.personalization_notes?.trim() ? <p className="whitespace-pre-line text-fg-muted">{p.personalization_notes}</p> : null}
          </div>
        ) : (
          <p className="text-sm text-fg-subtle">No call prep yet. It's written when the account is researched.</p>
        )}
      </Section>

      <Section title="About the account">
        {p.account ? <AccountBrief accountId={p.account.id} href={accountHref} /> : <p className="text-sm text-fg-subtle">Not on an account yet.</p>}
      </Section>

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
    </div>
  );
}
