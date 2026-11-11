import { ExternalLink } from "lucide-react";
import type { ReactNode } from "react";
import { Link } from "react-router-dom";

import {
  useGetCallBrief,
  useListCalls,
} from "@/shared/api/generated/calls/calls";
import type {
  CallBrief as CallBriefType,
  CallOptions,
  ProspectDetail,
} from "@/shared/api/generated/model";
import { formatRelative, humanize } from "@/shared/lib/format";
import { colorOf, labelOf } from "@/shared/lib/picklists";
import { Skeleton, Tag } from "@/shared/ui";
import { BuyingRoleTag } from "@/features/prospects/ProspectFlags";
import { CallPrep } from "./CallPrep";

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="flex flex-col gap-1.5">
      <h3 className="text-xs font-medium text-fg-muted">{title}</h3>
      {children}
    </section>
  );
}

/** The account in a few lines before dialling (10 Nov 2026): its industry, what it does and the angle already written on it. Read from the account; nothing is generated. */
function AboutAccount({
  brief: b,
  prospect,
}: {
  brief: CallBriefType | undefined;
  prospect: ProspectDetail;
}) {
  if (!prospect.account) return null;
  const facts = [
    b?.industry,
    b?.employees ? `${b.employees.toLocaleString()} people` : null,
  ]
    .filter(Boolean)
    .join(" · ");
  const empty = !facts && !b?.account_summary && !b?.account_angle;
  return (
    <Section title={`About ${prospect.account.name}`}>
      {empty ? (
        <p className="text-fg-subtle">
          Nothing on file about {prospect.account.name} yet.{" "}
          <Link
            to={`/accounts/${prospect.account.id}`}
            className="font-medium text-accent hover:underline"
          >
            Open the account
          </Link>
        </p>
      ) : (
        <dl className="flex flex-col gap-1.5">
          {facts ? <p className="text-xs text-fg-muted">{facts}</p> : null}
          {b?.account_summary ? (
            <div>
              <dt className="text-xs text-fg-subtle">What they do</dt>
              <dd className="text-fg">{b.account_summary}</dd>
            </div>
          ) : null}
          {b?.account_angle ? (
            <div>
              <dt className="text-xs text-fg-subtle">Potential angle</dt>
              <dd className="rounded-md border-l-2 border-accent bg-surface-raised px-2.5 py-1.5 text-fg">
                {b.account_angle}
              </dd>
            </div>
          ) : null}
        </dl>
      )}
    </Section>
  );
}

interface Props {
  prospect: ProspectDetail;
  options: CallOptions | undefined;
  now: Date;
}

/** What to know before dialling: who they are to us, the researched prep (what to say, and where the last conversation
 * left off), then what they've had from us and what's happening at the account. */
export function CallBrief({ prospect, options, now }: Props) {
  const brief = useGetCallBrief(prospect.id, { query: { staleTime: 60_000 } });
  const calls = useListCalls(
    { prospect_id: prospect.id, limit: 3 },
    { query: { staleTime: 30_000 } },
  );
  const b = brief.data;

  if (brief.isLoading) {
    return (
      <div className="flex flex-col gap-3">
        <Skeleton className="h-24" />
        <Skeleton className="h-16" />
      </div>
    );
  }
  return (
    <div className="flex flex-col gap-5 text-sm">
      {prospect.do_not_contact ? (
        <p className="rounded-md border border-danger bg-danger-soft px-2.5 py-2 text-fg">
          <span className="font-medium">Do not contact.</span>{" "}
          {prospect.do_not_contact_reason ?? "Don't call or email them."}
        </p>
      ) : null}

      <AboutAccount brief={b} prospect={prospect} />

      {b?.buying_role || b?.why_this_person ? (
        <Section title="Why this person">
          <div className="flex flex-col gap-1">
            <BuyingRoleTag value={b.buying_role} />
            {b.why_this_person ? (
              <p className="text-fg">{b.why_this_person}</p>
            ) : null}
            {b.evidence_url ? (
              <a
                href={b.evidence_url}
                target="_blank"
                rel="noreferrer"
                className="inline-flex items-center gap-1 text-xs font-medium text-accent hover:underline"
              >
                See the evidence <ExternalLink aria-hidden className="size-3" />
              </a>
            ) : null}
          </div>
        </Section>
      ) : null}

      <CallPrep prospectId={prospect.id} now={now} />

      {b?.last_reply ? (
        <Section title="Their last reply">
          <div className="rounded-md border border-line p-2.5">
            <div className="flex flex-wrap items-center gap-1.5">
              {b.last_reply.category ? (
                <Tag color="blue">{humanize(b.last_reply.category)}</Tag>
              ) : null}
              {b.last_reply.at ? (
                <span className="text-xs text-fg-subtle">
                  {formatRelative(b.last_reply.at, now)}
                </span>
              ) : null}
            </div>
            {b.last_reply.summary ? (
              <p className="mt-1 line-clamp-3 text-fg-muted">
                {b.last_reply.summary}
              </p>
            ) : null}
          </div>
        </Section>
      ) : null}

      {b?.campaign &&
      (b.campaign.emails_sent ||
        b.campaign.step !== null ||
        b.campaign.linkedin_status) ? (
        <Section title="Their outreach">
          <p className="text-fg-muted">
            {[
              b.campaign.step !== null
                ? `Campaign step ${b.campaign.step + 1}`
                : null,
              `${b.campaign.emails_sent} ${b.campaign.emails_sent === 1 ? "email" : "emails"} sent`,
              b.campaign.linkedin_status
                ? `LinkedIn: ${humanize(b.campaign.linkedin_status).toLowerCase()}`
                : null,
            ]
              .filter(Boolean)
              .join(" · ")}
          </p>
        </Section>
      ) : null}

      {b?.last_call_summary ? (
        <Section title="Last call">
          <p className="line-clamp-3 text-fg-muted">{b.last_call_summary}</p>
        </Section>
      ) : null}

      {b?.last_email ? (
        <Section title="Last email they got">
          <div className="rounded-md border border-line p-2.5">
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="font-medium text-fg">
                {b.last_email.subject}
              </span>
              <span className="text-xs text-fg-subtle">
                {formatRelative(b.last_email.sent_at, now)}
              </span>
            </div>
            {b.last_email.snippet ? (
              <p className="mt-1 line-clamp-3 text-fg-muted">
                {b.last_email.snippet}
              </p>
            ) : null}
          </div>
        </Section>
      ) : null}

      {calls.data?.items.length ? (
        <Section title={`Recent calls · ${calls.data.stats.total} in all`}>
          <ul className="flex flex-col gap-1.5">
            {calls.data.items.map((call) => (
              <li key={call.id} className="flex flex-col gap-0.5">
                <span className="flex flex-wrap items-center gap-1.5">
                  {call.disposition ? (
                    <Tag
                      color={colorOf(options?.dispositions, call.disposition)}
                    >
                      {labelOf(options?.dispositions, call.disposition)}
                    </Tag>
                  ) : (
                    <Tag>
                      {labelOf(options?.outcomes, call.outcome) ?? "Call"}
                    </Tag>
                  )}
                  <span className="text-xs text-fg-subtle">
                    {formatRelative(call.at, now)}
                    {call.actor
                      ? ` · ${call.actor.name}`
                      : call.actor_name
                        ? ` · ${call.actor_name}`
                        : ""}
                  </span>
                </span>
                {call.notes ? (
                  <span className="line-clamp-2 text-fg-muted">
                    {call.notes}
                  </span>
                ) : null}
              </li>
            ))}
          </ul>
        </Section>
      ) : null}

      {b?.signals.length ? (
        <Section title="At the account">
          <ul className="flex flex-col gap-1.5">
            {b.signals.map((signal, index) => (
              <li
                key={`${signal.title}-${index}`}
                className="flex flex-col gap-0.5"
              >
                <span className="flex items-center gap-1.5">
                  {signal.type ? (
                    <Tag color="purple">{humanize(signal.type)}</Tag>
                  ) : null}
                  {signal.url ? (
                    <a
                      href={signal.url}
                      target="_blank"
                      rel="noreferrer"
                      className="inline-flex items-center gap-1 text-fg hover:underline"
                    >
                      {signal.title ?? "Open"}{" "}
                      <ExternalLink aria-hidden className="size-3" />
                    </a>
                  ) : (
                    <span className="text-fg">{signal.title}</span>
                  )}
                </span>
                {signal.summary ? (
                  <span className="line-clamp-2 text-fg-muted">
                    {signal.summary}
                  </span>
                ) : null}
              </li>
            ))}
          </ul>
        </Section>
      ) : null}
    </div>
  );
}
