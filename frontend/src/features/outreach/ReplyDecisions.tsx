import { useState } from "react";
import { Link } from "react-router-dom";

import type { ReplyChoiceChoice, ReplyDecision } from "@/shared/api/generated/model";
import { decideOutreachReply } from "@/shared/api/generated/outreach/outreach";
import { isApiError } from "@/shared/api/http";
import { Button, Input, Tag, toast } from "@/shared/ui";
import { personHref } from "@/shared/session/workspaceHref";

const tomorrow = () => {
  const date = new Date();
  date.setDate(date.getDate() + 1);
  return date.toISOString().slice(0, 10);
};

function Decision({ item, index, onChanged }: { item: ReplyDecision; index: number; onChanged: () => void }) {
  const [busy, setBusy] = useState(false);
  const [picking, setPicking] = useState(false);
  const [on, setOn] = useState(item.return_date ?? "");

  const decide = async (choice: ReplyChoiceChoice, date?: string) => {
    setBusy(true);
    try {
      await decideOutreachReply(item.task_id, { choice, on: date ?? null });
      onChanged();
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "That didn't save");
      setBusy(false);
    }
  };

  const suggested = item.suggested_action;
  const tone = (action: string) => (suggested === action ? "primary" : "secondary");
  return (
    <li className="flex flex-col gap-2 px-3 py-2.5 text-sm" data-tour={`reply-decision-${index}`}>
      <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
        <Link to={personHref(item.contact_id)} className="font-medium break-words text-fg hover:underline" target="_blank" rel="noopener noreferrer" onClick={(event) => event.stopPropagation()}>
          {item.contact_name}
        </Link>
        {item.company_name ? <span className="text-fg-muted">at {item.company_name}</span> : null}
        {item.category_label ? <Tag>{item.category_label}</Tag> : null}
      </div>
      {item.summary ? <p className="break-words text-fg">{item.summary}</p> : null}
      {item.reason ? <p className="text-xs break-words text-fg-muted">{item.reason}</p> : null}
      {item.excerpt ? <blockquote className="border-l-2 border-line pl-2 text-xs break-words whitespace-pre-line text-fg-muted">{item.excerpt}</blockquote> : null}
      {item.opted_out ? <p className="text-xs text-fg-muted">They're marked do not contact and their campaign has stopped. Only an admin can undo this.</p> : null}
      {item.held ? <p className="text-xs text-warning">{item.held === 1 ? "1 draft is" : `${item.held} drafts are`} held until you decide.</p> : null}
      <div className="flex flex-wrap items-center gap-2">
        {item.campaign_waiting ? (
          <>
            <Button size="sm" variant={tone("pause_campaign")} disabled={busy} onClick={() => void decide("pause")}>
              Pause
            </Button>
            <Button size="sm" variant={tone("continue")} disabled={busy} onClick={() => void decide("continue")}>
              Continue anyway
            </Button>
            <Button size="sm" variant={tone("reschedule_after")} disabled={busy} aria-expanded={picking} onClick={() => setPicking((current) => !current)}>
              Reschedule
            </Button>
          </>
        ) : (
          <Button size="sm" disabled={busy} onClick={() => void decide("acknowledge")}>
            Got it
          </Button>
        )}
        {item.opted_out ? null : (
          <>
            {suggested === "mark_meeting_booked" ? (
              <Button size="sm" disabled={busy} variant={item.campaign_waiting ? "primary" : "secondary"} onClick={() => void decide("meeting_booked")}>
                Meeting booked
              </Button>
            ) : null}
            {suggested === "create_referral_contact" && item.referral_name ? (
              <Button size="sm" disabled={busy} variant={item.campaign_waiting ? "primary" : "secondary"} onClick={() => void decide("referral")}>
                Add {item.referral_name}
              </Button>
            ) : null}
            {suggested === "replace_contact" ? (
              <Button size="sm" disabled={busy} variant={item.campaign_waiting ? "primary" : "secondary"} onClick={() => void decide("replace")}>
                {item.referral_name ? `Add ${item.referral_name}` : "Find someone else"}
              </Button>
            ) : null}
          </>
        )}
      </div>
      {picking ? (
        <div className="flex flex-wrap items-center gap-2">
          <Input aria-label="Back on" type="date" className="h-8 w-40" min={tomorrow()} value={on} onChange={(event) => setOn(event.target.value)} />
          <Button size="sm" variant="primary" disabled={busy || !on} onClick={() => void decide("reschedule", on)}>
            Bring it back then
          </Button>
        </div>
      ) : null}
    </li>
  );
}

/** Someone replied, and what happens to their campaign is the rep's call. Nothing goes until they make it. Only an opt-out has already been dealt with. */
export function ReplyDecisions({ decisions, onChanged }: { decisions: ReplyDecision[]; onChanged: () => void }) {
  if (!decisions.length) return null;
  return (
    <section aria-label="Replies to decide on" className="flex flex-col gap-2" data-tour="review-reply-decisions">
      <h2 className="flex flex-wrap items-center gap-2 text-sm font-semibold text-fg">
        Replies to decide on <Tag className="tabular-nums">{decisions.length}</Tag>
      </h2>
      <ul className="divide-y divide-line-subtle rounded-lg border border-line">
        {decisions.map((item, index) => (
          <Decision key={item.task_id} item={item} index={index} onChanged={onChanged} />
        ))}
      </ul>
    </section>
  );
}
