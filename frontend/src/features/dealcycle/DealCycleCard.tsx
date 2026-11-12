import { AlertTriangle, Ban, CalendarPlus, ExternalLink, FileText, Mail, Sheet, X } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";

import {
  acknowledgeDealDraft, approveDealDocument, approveDealDocumentPricing, approveDealDraft, approveDealDraftLater, approveDealDraftPricing, cancelDealDraftSendLater, editDealDraft, getDealDraftSendSlots, regenerateDealDocument, regenerateDealDraft, reopenDealDraft,
} from "@/shared/api/generated/deal-cycle/deal-cycle"; // prettier-ignore
import type { CycleAttachment, CycleCard } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { RepNotAFitDialog } from "@/features/accounts/RepNotAFitDialog";
import { MessageCheckBox } from "@/features/reach/MessageCheckBox";
import { ClearedByEmail } from "./EmailProof";
import { EditAttachments } from "./EditAttachments";
import { EditRecipients } from "./EditRecipients";
import { SetAsideDialog, type SetAside } from "./SetAsideDialog";
import { useToneGate } from "@/features/reach/useToneGate";
import { goesOut } from "@/features/outreach/goesOut";
import { SendLater } from "@/features/outreach/SendLater";
import { TheirTimes } from "@/features/reach/TheirTime";
import { useWatchtowerGate } from "@/features/reach/WatchtowerUpdate";
import { SendingFrom, SignedWith } from "@/features/reach/SendingFrom";
import { Badge, Button, Field, Input, MessageEditor, MessageText, Tag, toast } from "@/shared/ui";

const ICON = { email: Mail, invite: CalendarPlus, doc: FileText, roi_model: Sheet };
const KIND = { email: "Email", invite: "Invite", doc: "Document", roi_model: "ROI model" };
const FINISHED = new Set(["approved", "sending", "sent", "sent_gmail", "resolved", "skipped"]);
const STATUS: Record<string, string> = { approved: "Goes within a minute", sending: "Sending", sent: "Sent", sent_gmail: "Sent from Gmail", resolved: "Cleared", failed: "Didn't go", pending: "Being made" };

function Warnings({ card }: { card: CycleCard }) {
  if (!card.ae_checklist?.length && !card.flags?.length) return null;
  return (
    <div className="flex flex-col gap-1.5" data-tour="cycle-checklist">
      {card.ae_checklist?.length ? (
        <div className="rounded-md border border-line bg-surface-overlay px-3 py-2 text-xs">
          <p className="font-medium text-fg">Check before sending (never sent to them)</p>
          <ul className="mt-1 list-disc pl-4 text-fg-muted">
            {card.ae_checklist.map((item) => (
              <li key={item} className="break-words">
                {item}
              </li>
            ))}
          </ul>
        </div>
      ) : null}
      {card.flags?.map((flag) => (
        <p key={flag} className="flex items-start gap-1.5 break-words rounded-md bg-tag-amber-bg px-3 py-2 text-xs text-tag-amber-fg">
          <AlertTriangle aria-hidden className="mt-0.5 size-3.5 shrink-0" /> {flag}
        </p>
      ))}
    </div>
  );
}

const attachmentKey = (item: CycleAttachment) => item.document_id ?? item.url;
/** Whether the list is what the card already has, so Save sends attachments only when the rep changed them. */
function sameFiles(now: CycleAttachment[], before: CycleAttachment[] | undefined) {
  const was = before ?? [];
  return now.length === was.length && now.every((item, index) => attachmentKey(item) === attachmentKey(was[index]));
}

/** Whether To and Copy are what the card already has, so Save sends them only when the rep changed them. */
function sameList(now: { to: string[]; cc: string[] }, card: CycleCard) {
  const same = (a: string[], b: string[] | undefined) => a.length === (b ?? []).length && a.every((item, index) => item === (b ?? [])[index]);
  return same(now.to, card.to) && same(now.cc, card.cc);
}

function Attachments({ card }: { card: CycleCard }) {
  if (!card.attachments?.length) return null;
  return (
    <div className="flex flex-col gap-1 text-xs" data-tour="cycle-attachments">
      <p className="font-medium text-fg">Attached</p>
      <ul className="flex flex-col gap-1">
        {card.attachments.map((item) => (
          <li key={item.url} className="min-w-0 break-words">
            <a href={item.url} target="_blank" rel="noreferrer" className="text-accent hover:underline">
              {item.name}
            </a>
            {item.reason ? <span className="text-fg-muted">: {item.reason}</span> : null}
          </li>
        ))}
      </ul>
    </div>
  );
}

/** One thing on the Deal cycle tab, with the deal, why it exists, the draft and what goes with it (spec 33.7). */
export function DealCycleCard({ card, tour, onChanged, onNext }: { card: CycleCard; tour?: string; onChanged: () => void; onNext?: () => void }) {
  const [editing, setEditing] = useState(false);
  const [subject, setSubject] = useState(card.subject ?? "");
  const [body, setBody] = useState(card.body ?? "");
  const [files, setFiles] = useState<CycleAttachment[]>(card.attachments ?? []);
  const [people, setPeople] = useState({ to: card.to ?? [], cc: card.cc ?? [] });
  const [busy, setBusy] = useState(false);
  const [notFit, setNotFit] = useState(false);
  const [aside, setAside] = useState<SetAside | null>(null);
  const isDoc = card.type === "doc" || card.type === "roi_model";
  const Icon = ICON[card.type as keyof typeof ICON] ?? Mail;
  // ``next``: it finished the card, so go on to the next one (53.5). A failed one stays put.
  const act = async (work: () => Promise<unknown>, done: string, next = false) => {
    setBusy(true);
    try {
      await work();
      toast.success(done);
      setEditing(false);
      onChanged();
      if (next) onNext?.();
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "That didn't work");
    } finally {
      setBusy(false);
    }
  };
  const tone = useToneGate("email", null);
  const watchtower = useWatchtowerGate();
  const approve = async () => {
    if (!isDoc && !watchtower.pass()) return;
    if (card.type === "email") {
      const read = await tone.pass(card.body ?? "");
      if (!read.go) return;
    }
    await act(() => (isDoc ? approveDealDocument(card.id) : approveDealDraft(card.id)), isDoc ? "Approved" : "Approved. It goes within a minute.", true);
  };
  // Send later: the same approval, with the time the rep picked. Every check runs when it's due.
  const approveFor = async (at: Date) => {
    if (!watchtower.pass()) return false;
    const read = await tone.pass(card.body ?? "");
    if (!read.go) return false;
    await act(() => approveDealDraftLater(card.id, { send_after: at.toISOString() }), "Approved for later.", true);
  };
  const waitingOnPricing = card.pricing_required && !card.pricing_approved;
  const later = card.status === "approved" && card.send_after ? card.send_after : null;
  const finished = FINISHED.has(card.status);
  return (
    <article aria-label={`${KIND[card.type as keyof typeof KIND] ?? "Draft"} for ${card.deal_name}`} id={`cycle-${card.id}`} tabIndex={-1} className="flex scroll-mt-4 flex-col gap-3 rounded-lg border border-line p-3 text-sm outline-none focus-visible:ring-2 focus-visible:ring-accent md:p-4" data-tour={tour}>
      <header className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0 flex-1 basis-56">
          <p className="flex flex-wrap items-center gap-1.5 font-medium text-fg">
            <Icon aria-hidden className="size-4 shrink-0 text-fg-muted" />
            <Link to={`/deals/${card.deal_id}`} className="break-words hover:underline">
              {card.deal_name}
            </Link>
            <Tag>{card.stage_label}</Tag>
          </p>
          <p className="mt-0.5 break-words text-xs text-fg-muted">
            {card.prompt_title}
            {card.prompt_version ? `, prompt version ${card.prompt_version}` : ""}
          </p>
        </div>
        <span className="flex flex-wrap items-center justify-end gap-1.5">
          {card.sending_from ? <SendingFrom from={card.sending_from} /> : null}
          {card.edited ? <Badge tone="info">Edited</Badge> : null}
          {waitingOnPricing ? <Badge tone="warning">{card.pricing_waiting_on ? `Pricing: waiting on ${card.pricing_waiting_on}` : "Pricing needs approving"}</Badge> : null}
          {STATUS[card.status] ? <Badge tone={card.status === "failed" ? "danger" : "neutral"}>{later ? `Scheduled ${goesOut(later).replace("Goes out at", "for")}` : STATUS[card.status]}</Badge> : null}
        </span>
      </header>
      {card.why ? (
        <p className="break-words text-xs text-fg-muted" data-tour="cycle-why">
          Why this exists: {card.why}
        </p>
      ) : null}
      {card.error ? <p className="break-words rounded-md bg-tag-red-bg px-3 py-2 text-xs text-tag-red-fg">{card.error}</p> : null}
      {card.resolved_note ? (
        <p className="flex flex-wrap items-center gap-2 break-words text-xs text-fg-muted" data-tour="cycle-cleared">
          <span>Cleared: {card.resolved_note}.</span>
          <button type="button" className="text-accent hover:underline" disabled={busy} onClick={() => void act(() => reopenDealDraft(card.id), "Reopened. It's waiting again.")}>
            Reopen
          </button>
        </p>
      ) : null}
      {card.cleared_by ? <ClearedByEmail dealId={card.deal_id} proof={card.cleared_by} busy={busy} onReopen={() => void act(() => reopenDealDraft(card.id), "Reopened. It's waiting again.")} /> : null}
      {isDoc ? (
        <p className="flex flex-wrap items-center gap-2">
          <span className="min-w-0 break-words font-medium text-fg">{card.subject}</span>
          {card.url ? (
            <a href={card.url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-accent hover:underline" data-tour="cycle-open-doc">
              <ExternalLink aria-hidden className="size-3.5" /> Open in Google
            </a>
          ) : null}
        </p>
      ) : editing ? (
        <div className="flex flex-col gap-2">
          <Field label="Subject">
            <Input value={subject} onChange={(event) => setSubject(event.target.value)} />
          </Field>
          <div className="relative">
            <Field label="Message">
              <MessageEditor aria-label="Message" value={body} onChange={setBody} />
            </Field>
            {body ? (
              <Button size="sm" variant="ghost" className="absolute right-1 bottom-1" onClick={() => setBody("")}>
                <X aria-hidden className="size-3.5" /> Clear
              </Button>
            ) : null}
          </div>
        </div>
      ) : (
        <div className="flex flex-col gap-1">
          <p className="break-words text-xs text-fg-muted">
            {card.sender ? `From ${card.sender.name}'s own inbox` : "Nobody to send it yet"}
            {card.to?.length ? ` to ${card.to.join(", ")}` : ""}
            {card.cc?.length ? `, copying ${card.cc.join(", ")}` : ""}
          </p>
          {card.type === "email" && card.to?.length ? <TheirTimes emails={card.to} /> : null}
          {card.subject ? <p className="break-words font-medium text-fg">{card.subject}</p> : null}
          {card.rewriting ? <p className="text-fg-muted">Being rewritten…</p> : <p className="whitespace-pre-wrap break-words text-fg" data-tour="cycle-body"><MessageText text={card.body ?? ""} /></p>}
        </div>
      )}
      <SignedWith signature={card.sending_from?.signature} />
      {card.can_act && !finished && !editing ? (
        <MessageCheckBox
          check={card.message_check}
          tone={{ reading: tone.reading, flags: tone.shown(card.body ?? "")?.flags, note: tone.shown(card.body ?? "")?.note }}
          onTake={(text) => {
            setBody(text);
            void act(() => editDealDraft(card.id, { subject, body: text }), "Saved");
          }}
        />
      ) : null}
      {editing && card.type === "email" ? <EditRecipients draftId={card.id} to={people.to} cc={people.cc} onChange={setPeople} disabled={busy} /> : null}
      {editing && !isDoc ? <EditAttachments dealId={card.deal_id} value={files} onChange={setFiles} disabled={busy} /> : <Attachments card={card} />}
      <Warnings card={card} />
      {card.can_approve_pricing ? (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-line px-3 py-2 text-xs text-fg">
          <span className="min-w-0 flex-1 basis-48">{card.pricing_first_approved ? "This has had its first approval. Yours is the final one." : "This has pricing or commercial terms in it, so it's yours to look at."}</span>
          <Button size="sm" variant="primary" disabled={busy} onClick={() => void act(() => (isDoc ? approveDealDocumentPricing(card.id) : approveDealDraftPricing(card.id)), "Pricing approved")}>
            Approve pricing
          </Button>
        </div>
      ) : null}
      {card.can_act && !finished ? (
        <footer className="flex flex-wrap items-center justify-end gap-2" data-tour="cycle-actions">
          {editing ? (
            <>
              <Button size="sm" variant="ghost" disabled={busy} onClick={() => { setFiles(card.attachments ?? []); setPeople({ to: card.to ?? [], cc: card.cc ?? [] }); setEditing(false); }}>
                Cancel
              </Button>
              <Button size="sm" variant="primary" disabled={busy} onClick={() => void act(() => editDealDraft(card.id, { subject, body, ...(card.type === "email" && !sameList(people, card) ? people : {}), ...(sameFiles(files, card.attachments) ? {} : { attachments: files.map((item) => ({ ...item })) }) }), "Saved")}>
                Save
              </Button>
            </>
          ) : (
            <>
              <Button size="sm" variant="ghost" disabled={busy} data-tour="cycle-ignore" onClick={() => setAside("ignore")}>
                Ignore
              </Button>
              <Button size="sm" variant="ghost" disabled={busy} data-tour="cycle-snooze" onClick={() => setAside("snooze")}>
                Snooze
              </Button>
              {/* Rakesh, 4 Nov: no bare Skip on a card; 10 Nov: Ignore (it asks why) and Snooze (a day) instead. Clear and Regenerate change the words; Mark not fit goes to Annie. */}
              {card.account_id ? (
                <Button size="sm" variant="ghost" disabled={busy} data-tour="cycle-not-fit" onClick={() => setNotFit(true)}>
                  <Ban aria-hidden className="size-3.5" /> Mark not fit
                </Button>
              ) : null}
              <Button size="sm" variant="ghost" disabled={busy || card.rewriting} onClick={() => void act(() => (isDoc ? regenerateDealDocument(card.id, {}) : regenerateDealDraft(card.id, {})), "Being rewritten")}>
                Regenerate
              </Button>
              {isDoc ? null : (
                <Button size="sm" disabled={busy} data-tour="cycle-edit" onClick={() => { setFiles(card.attachments ?? []); setPeople({ to: card.to ?? [], cc: card.cc ?? [] }); setEditing(true); }}>
                  Edit
                </Button>
              )}
              {card.type === "email" ? <SendLater tour="cycle-send-later" loadSlots={(tz) => getDealDraftSendSlots(card.id, { tz })} disabled={busy || waitingOnPricing || card.rewriting || card.status === "pending" || Boolean(card.message_check?.stops.length)} onPick={approveFor} /> : null}
              <Button size="sm" variant="primary" disabled={busy || waitingOnPricing || card.rewriting || card.status === "pending" || Boolean(card.message_check?.stops.length)} data-tour="cycle-approve" onClick={() => void approve()}>
                {tone.reading ? "Reading the tone…" : tone.anyway(card.body ?? "") ? "Send anyway" : isDoc ? "Approve" : "Approve and send"}
              </Button>
            </>
          )}
        </footer>
      ) : null}
      {later ? (
        <footer className="flex flex-wrap items-center gap-2">
          <Button size="sm" variant="ghost" disabled={busy} data-tour="cycle-cancel-later" onClick={() => void act(() => cancelDealDraftSendLater(card.id), "Taken back. It's a draft again.")}>
            Cancel send later
          </Button>
        </footer>
      ) : null}
      {card.acknowledge_only && !finished ? (
        <footer className="flex flex-wrap items-center justify-between gap-2" data-tour="cycle-acknowledge">
          <span className="min-w-0 flex-1 basis-48 text-xs text-fg-muted">{card.copied_note}</span>
          {card.acknowledged_at ? (
            <span className="text-xs text-fg-muted">Acknowledged</span>
          ) : (
            <Button size="sm" variant="primary" disabled={busy} onClick={() => void act(() => acknowledgeDealDraft(card.id), "Acknowledged", true)}>
              Acknowledged
            </Button>
          )}
        </footer>
      ) : null}
      {!card.acknowledge_only && card.acknowledged_by ? <p className="text-xs text-fg-muted">{card.acknowledged_by.split(" ")[0]} saw this</p> : null}
      {watchtower.notice}
      {aside ? <SetAsideDialog cardId={card.id} isDoc={isDoc} kind={aside} onClose={() => setAside(null)} onDone={() => { setAside(null); onChanged(); onNext?.(); }} /> : null}
      {notFit && card.account_id ? <RepNotAFitDialog account={{ id: card.account_id, name: card.account }} onClose={() => setNotFit(false)} onDone={() => { setNotFit(false); onChanged(); }} /> : null}
    </article>
  );
}
