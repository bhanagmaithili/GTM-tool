import { ChevronDown, ChevronRight, Copy, ExternalLink } from "lucide-react";
import { useState, type ReactNode } from "react";

import { useGetCallBrief, useListCalls } from "@/shared/api/generated/calls/calls";
import type { CallOptions, ProspectDetail } from "@/shared/api/generated/model";
import { formatRelative, humanize } from "@/shared/lib/format";
import { colorOf, labelOf } from "@/shared/lib/picklists";
import { Skeleton, Tag, toast } from "@/shared/ui";

function Section({ title, children, action }: { title: string; children: ReactNode; action?: ReactNode }) {
  return (
    <section className="flex flex-col gap-1.5">
      <h3 className="flex items-center justify-between text-xs font-medium text-fg-muted">
        {title}
        {action}
      </h3>
      {children}
    </section>
  );
}

function copy(text: string, what: string) {
  void navigator.clipboard.writeText(text).then(() => toast.success(`${what} copied`));
}

interface Props {
  prospect: ProspectDetail;
  options: CallOptions | undefined;
  now: Date;
}

/** What to know before dialling: what to say, what they've had from us, what's happening at the account. */
export function CallBrief({ prospect, options, now }: Props) {
  const brief = useGetCallBrief(prospect.id, { query: { staleTime: 60_000 } });
  const calls = useListCalls({ prospect_id: prospect.id, limit: 3 }, { query: { staleTime: 30_000 } });
  const [objectionsOpen, setObjectionsOpen] = useState(false);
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
      {b ? (
        <Section title={b.talking_points_generic ? "Talking points (for this persona)" : "Talking points"}>
          <ul className="flex list-disc flex-col gap-1 pl-4 text-fg marker:text-fg-subtle">
            {b.talking_points.map((point) => (
              <li key={point}>{point}</li>
            ))}
          </ul>
        </Section>
      ) : null}

      {prospect.conversation_starter || prospect.personalization_notes ? (
        <Section title="Opener">
          {prospect.conversation_starter ? <p className="text-fg">{prospect.conversation_starter}</p> : null}
          {prospect.personalization_notes ? <p className="text-fg-muted">{prospect.personalization_notes}</p> : null}
        </Section>
      ) : null}

      {b?.last_email ? (
        <Section title="Last email they got">
          <div className="rounded-md border border-line p-2.5">
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="font-medium text-fg">{b.last_email.subject}</span>
              <span className="text-xs text-fg-subtle">{formatRelative(b.last_email.sent_at, now)}</span>
              {b.last_email.clicked ? <Tag color="green">Clicked</Tag> : b.last_email.opened ? <Tag color="blue">Opened</Tag> : <Tag>Not opened</Tag>}
            </div>
            {b.last_email.snippet ? <p className="mt-1 line-clamp-3 text-fg-muted">{b.last_email.snippet}</p> : null}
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
                    <Tag color={colorOf(options?.dispositions, call.disposition)}>{labelOf(options?.dispositions, call.disposition)}</Tag>
                  ) : (
                    <Tag>{labelOf(options?.outcomes, call.outcome) ?? "Call"}</Tag>
                  )}
                  <span className="text-xs text-fg-subtle">
                    {formatRelative(call.at, now)}
                    {call.actor ? ` · ${call.actor.name}` : call.actor_name ? ` · ${call.actor_name}` : ""}
                  </span>
                </span>
                {call.notes ? <span className="line-clamp-2 text-fg-muted">{call.notes}</span> : null}
              </li>
            ))}
          </ul>
        </Section>
      ) : null}

      {b?.signals.length ? (
        <Section title="At the account">
          <ul className="flex flex-col gap-1.5">
            {b.signals.map((signal, index) => (
              <li key={`${signal.title}-${index}`} className="flex flex-col gap-0.5">
                <span className="flex items-center gap-1.5">
                  {signal.type ? <Tag color="purple">{humanize(signal.type)}</Tag> : null}
                  {signal.url ? (
                    <a href={signal.url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-fg hover:underline">
                      {signal.title ?? "Open"} <ExternalLink aria-hidden className="size-3" />
                    </a>
                  ) : (
                    <span className="text-fg">{signal.title}</span>
                  )}
                </span>
                {signal.summary ? <span className="line-clamp-2 text-fg-muted">{signal.summary}</span> : null}
              </li>
            ))}
          </ul>
        </Section>
      ) : null}

      {b?.linkedin_message ? (
        <Section
          title="Drafted LinkedIn message"
          action={
            <button type="button" onClick={() => copy(b.linkedin_message ?? "", "Message")} className="inline-flex items-center gap-1 hover:text-fg">
              <Copy className="size-3" /> Copy
            </button>
          }
        >
          <p className="whitespace-pre-wrap text-fg-muted">{b.linkedin_message}</p>
        </Section>
      ) : null}

      {b?.objections.length ? (
        <section>
          <button type="button" onClick={() => setObjectionsOpen(!objectionsOpen)} aria-expanded={objectionsOpen} className="inline-flex items-center gap-1 text-xs font-medium text-fg-muted hover:text-fg">
            {objectionsOpen ? <ChevronDown className="size-3.5" /> : <ChevronRight className="size-3.5" />} Objection handles ({b.objections.length})
          </button>
          {objectionsOpen ? (
            <dl className="mt-1.5 flex flex-col gap-2">
              {b.objections.map((item) => (
                <div key={item.objection}>
                  <dt className="font-medium text-fg">“{item.objection}”</dt>
                  <dd className="text-fg-muted">{item.response}</dd>
                </div>
              ))}
            </dl>
          ) : null}
        </section>
      ) : null}

      {b?.industry || b?.outreach_lane ? (
        <p className="text-xs text-fg-subtle">
          {[b.industry, b.employees ? `${b.employees.toLocaleString()} people` : null, b.outreach_lane ? humanize(b.outreach_lane) : null].filter(Boolean).join(" · ")}
        </p>
      ) : null}
    </div>
  );
}
