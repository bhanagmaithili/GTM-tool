import { useQueryClient } from "@tanstack/react-query";
import { ClipboardCheck, Mail, Phone } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";

import { useChannelLabel } from "@/features/marketing/useChannels";
import { gmailCompose } from "@/features/prospects/links";
import { useGetDealOptions } from "@/shared/api/generated/deals/deals";
import { getGetMyDayQueryKey } from "@/shared/api/generated/my-day/my-day";
import type { Callable, DealAttention, NewLead, Reply } from "@/shared/api/generated/model";
import { updateDeal } from "@/shared/api/legacy";
import { cn } from "@/shared/lib/cn";
import { formatRelative, humanize } from "@/shared/lib/format";
import { money } from "@/shared/lib/money";
import { Beacon, Button, Input, Tag, toast, type TagColor } from "@/shared/ui";

const hours = (ms: number) => Math.max(1, Math.round(Math.abs(ms) / 3_600_000));
const FIRST = 5;

/** The first few, then a button for the rest, so one long list doesn't push the others off the page. */
function useFirstFew<T>(items: T[]) {
  const [all, setAll] = useState(false);
  const hidden = all ? 0 : Math.max(0, items.length - FIRST);
  const more = hidden ? (
    <Button size="sm" variant="ghost" className="self-start" onClick={() => setAll(true)}>
      Show {hidden} more
    </Button>
  ) : null;
  return { shown: all ? items : items.slice(0, FIRST), more };
}

/** Marketing accounts handed to you that you haven't touched, against the 24-hour pickup. */
export function NewLeads({ leads, now, onCall }: { leads: NewLead[]; now: Date; onCall: (person: Callable) => void }) {
  const { shown, more } = useFirstFew(leads);
  const channelName = useChannelLabel(leads.some((lead) => lead.channel));
  return (
    <>
      <ul className="flex flex-col gap-2">
        {shown.map((lead) => {
          const left = new Date(lead.due_at).getTime() - now.getTime();
          return (
            <li key={lead.account.id} className="rounded-lg border border-line p-2.5 text-sm">
              <div className="flex flex-wrap items-center gap-2">
                <Link to={`/accounts/${lead.account.id}`} className="font-medium text-fg hover:underline">
                  {lead.account.name}
                </Link>
                {lead.channel ? <Tag color="green">{channelName(lead.channel)}</Tag> : null}
                <span className={cn("ml-auto inline-flex items-center gap-1.5 text-xs font-medium", left < 0 ? "text-danger" : left < 6 * 3_600_000 ? "text-warning" : "text-fg-muted")}>
                  {/* The beacon: this lead is waiting and its pickup clock is running. */}
                  {left < 0 ? null : <Beacon tone={left < 6 * 3_600_000 ? "warning" : "brand"} className="size-1.5" />}
                  {left < 0 ? `${hours(left)}h past the 24-hour pickup` : `Pick up within ${hours(left)}h`}
                </span>
              </div>
              {lead.prospects.length ? (
                <ul className="mt-1.5 flex flex-col gap-1">
                  {lead.prospects.map((person) => (
                    <li key={person.id} className="flex items-center gap-2">
                      <Link to={`/prospects/${person.id}`} className="min-w-0 flex-1 truncate text-fg hover:underline">
                        {person.name}
                        {person.title ? <span className="text-fg-muted"> · {person.title}</span> : null}
                      </Link>
                      {person.phone ? (
                        <Button size="sm" onClick={() => onCall(person)}>
                          <Phone /> Call
                        </Button>
                      ) : person.email ? (
                        <Button asChild size="sm" variant="ghost">
                          <a href={gmailCompose(person.email)} target="_blank" rel="noreferrer">
                            <Mail /> Email
                          </a>
                        </Button>
                      ) : null}
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="mt-1 text-xs text-fg-muted">No prospects on it yet: find people on the account.</p>
              )}
            </li>
          );
        })}
      </ul>
      {more}
    </>
  );
}

/** Prospects who wrote back that you haven't answered: what the Reply Agent made of a campaign reply, and where to answer it. */
export function Replies({ replies, now, onCall }: { replies: Reply[]; now: Date; onCall: (person: Callable) => void }) {
  return (
    <ul className="flex flex-col gap-2">
      {replies.map((reply) => (
        <li key={reply.activity_id} className="rounded-lg border border-line p-2.5 text-sm">
          <div className="flex items-center gap-2">
            <Link to={`/prospects/${reply.prospect.id}`} className="font-medium text-fg hover:underline">
              {reply.prospect.name}
            </Link>
            {reply.category ? <Tag color="purple">{reply.category}</Tag> : null}
            <span className="text-xs text-fg-subtle">{formatRelative(reply.at, now)}</span>
          </div>
          {reply.subject ? <div className="text-fg">{reply.subject}</div> : null}
          {reply.summary || reply.snippet ? <p className="line-clamp-2 text-fg-muted">{reply.summary ?? reply.snippet}</p> : null}
          <div className="mt-1.5 flex gap-1.5">
            {reply.on_review_send ? (
              <Button asChild size="sm" variant="primary">
                <Link to="/review-send">
                  <ClipboardCheck /> Open Review & send
                </Link>
              </Button>
            ) : reply.prospect.email ? (
              <Button asChild size="sm" variant="primary">
                <a href={gmailCompose(reply.prospect.email)} target="_blank" rel="noreferrer">
                  <Mail /> Reply
                </a>
              </Button>
            ) : null}
            {reply.prospect.phone ? (
              <Button size="sm" onClick={() => onCall(reply.prospect)}>
                <Phone /> Call
              </Button>
            ) : null}
          </div>
        </li>
      ))}
    </ul>
  );
}

const REASONS: Record<string, { label: (d: DealAttention) => string; color: TagColor }> = {
  waiting_on_us: { label: () => "They're waiting on us", color: "orange" },
  next_step_overdue: { label: () => "Next step overdue", color: "red" },
  no_next_step: { label: () => "No next step", color: "amber" },
  stalled: {
    label: (d) => `Over stage limit · ${d.days_in_stage}d in stage`,
    color: "amber",
  },
  no_touch: { label: () => "No touch in 14+ days", color: "gray" },
  no_contact: { label: () => "No contact on it", color: "gray" },
};

/** Your open deals that need a move, with the next step editable right here. */
export function DealsNeedingYou({ deals, canAct }: { deals: DealAttention[]; canAct: boolean }) {
  const queryClient = useQueryClient();
  const { data: options } = useGetDealOptions({
    query: { staleTime: 5 * 60_000, enabled: deals.length > 0 },
  });
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  const { shown, more } = useFirstFew(deals);
  const save = async (deal: DealAttention) => {
    const nextStep = (drafts[deal.id] ?? "").trim();
    if (!nextStep) return;
    try {
      await updateDeal(deal.id, { next_step: nextStep });
      setDrafts((current) => ({ ...current, [deal.id]: "" }));
      toast.success("Next step saved", {
        description: "It's due in three business days unless you change it on the deal.",
      });
      void queryClient.invalidateQueries({ queryKey: getGetMyDayQueryKey() });
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "The next step didn't save");
    }
  };
  return (
    <>
      <ul className="flex flex-col gap-2">
        {shown.map((deal) => (
          <li key={deal.id} className="rounded-lg border border-line p-2.5 text-sm">
            <div className="flex flex-wrap items-center gap-2">
              <Link to={`/deals/${deal.id}`} className="font-medium text-fg hover:underline">
                {deal.name}
              </Link>
              <span className="text-xs text-fg-muted">
                {options?.stages.find((s) => s.id === deal.stage)?.label ?? humanize(deal.stage)} · {money(deal.value, deal.currency)}
              </span>
            </div>
            <div className="mt-1 flex flex-wrap gap-1">
              {deal.reasons.map((reason) => (
                <Tag key={reason} color={REASONS[reason]?.color ?? "gray"}>
                  {REASONS[reason]?.label(deal) ?? humanize(reason)}
                </Tag>
              ))}
            </div>
            {deal.next_step ? <p className="mt-1 text-fg-muted">Next: {deal.next_step}</p> : null}
            {canAct && (deal.reasons.includes("no_next_step") || deal.reasons.includes("next_step_overdue")) ? (
              <form
                className="mt-1.5 flex gap-1.5"
                onSubmit={(event) => {
                  event.preventDefault();
                  void save(deal);
                }}
              >
                <Input
                  aria-label={`Next step for ${deal.name}`}
                  value={drafts[deal.id] ?? ""}
                  onChange={(event) =>
                    setDrafts((current) => ({
                      ...current,
                      [deal.id]: event.target.value,
                    }))
                  }
                  placeholder={deal.next_step ? "What's the new next step?" : "What happens next?"}
                  className="h-7 flex-1"
                />
                <Button type="submit" size="sm" disabled={!(drafts[deal.id] ?? "").trim()}>
                  Save
                </Button>
              </form>
            ) : null}
          </li>
        ))}
      </ul>
      {more}
    </>
  );
}
