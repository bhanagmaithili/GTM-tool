import { Ban, Phone, X } from "lucide-react";
import { useEffect, useState } from "react";
import { EditDetailsLink } from "@/features/calls/EditDetailsLink";

import type { DraftCard, DraftDetail } from "@/shared/api/generated/model";
import {
  approveOutreachDraft, approveOutreachDraftLater, editOutreachDraft, getSendSlots, markOutreachDraftSent, openOutreachDraft, readOutreachDraftTone, regenerateOutreachDraft, unapproveOutreachDraft,
} from "@/shared/api/generated/outreach/outreach"; // prettier-ignore
import { isApiError } from "@/shared/api/http";
import { Button, Field, Input, Kbd, MessageEditor, Textarea, Tooltip, toast } from "@/shared/ui";
import { MessageCheckBox } from "@/features/reach/MessageCheckBox";
import { CONNECT_LIMIT, messageRows } from "@/features/reach/reach";
import { SendingFrom, SignedWith } from "@/features/reach/SendingFrom";
import { cn } from "@/shared/lib/cn";
import { useToneGate } from "@/features/reach/useToneGate";
import { useWatchtowerGate } from "@/features/reach/WatchtowerUpdate";
import { RepNotAFitDialog } from "@/features/accounts/RepNotAFitDialog";
import { deliveryLine } from "@/features/delivery/deliveryWords";
import { NeedsYouActions } from "@/features/delivery/NeedsYouActions";
import { MarkConnectSent } from "./MarkConnectSent";
import { MarkSentChecked } from "./MarkSentChecked";
import { useSendNow } from "@/features/delivery/useSendNow";
import { TheirTime } from "@/features/reach/TheirTime";
import { Context, Regenerate } from "./DraftContext";
import { FromPicker } from "./FromPicker";
import { MeetingNote } from "./MeetingNote";
import { PauseCampaignButton } from "./PauseCampaignButton";
import { isHeld } from "./held";
import { LinkedInProgressLine } from "./LinkedInProgressLine";
import { isLinkedIn, lacksAddress, typing } from "./cardFacts";
import { OpenLink } from "./OpenLink";
import { openTheirLinkedIn } from "./openLinkedIn";
import { SendLater } from "./SendLater";
import { SendManually } from "./SendManually";
import { useDraftTone } from "./useDraftTone";
import { goesOut } from "./goesOut";


interface Props {
  card: DraftCard;
  readOnly: boolean;
  onDone: () => void;
  onChanged: () => void;
  onCall: () => void;
  watchtowerOn?: boolean;
  /** Watchtower will itself send this rep's LinkedIn steps. False: it only reads, so the rep sends by hand (Approve and open link). */
  watchtowerSends?: boolean;
  verifyMarkSent?: boolean;
}

/** A step opened: what it's for and who it's to on one side, the words on the other, and everything a rep can do with them. */
export function DraftPanel({ card, readOnly, onDone, onChanged, onCall, watchtowerOn, watchtowerSends, verifyMarkSent }: Props) {
  const [detail, setDetail] = useState<DraftDetail | null>(null);
  const [subject, setSubject] = useState(card.subject ?? "");
  const [body, setBody] = useState(card.body ?? "");
  const [busy, setBusy] = useState(false);
  const [notFit, setNotFit] = useState(false);
  // Not a fit account or a rejected person (fit_hold): nothing can go, so only Pause is offered. Approving one used to hold it again at once.
  const fitHeld = isHeld(card);
  const editable = !readOnly && card.status === "draft" && !fitHeld && card.channel !== "call_task" && !card.drafting;
  const dirty = subject !== (card.subject ?? "") || body !== (card.body ?? "");
  // What's typed but not saved yet is checked when it's saved, and again by the server at Approve.
  const held = !dirty && Boolean(card.message_check?.stops.length);
  const approvable = editable && !held && (card.channel === "linkedin_connect" || body.trim().length > 0);
  const kept = useDraftTone(card, editable);
  const gate = useToneGate(card.channel, card.contact.id, () => readOutreachDraftTone(card.id));
  const watchtower = useWatchtowerGate();
  const sendNow = useSendNow(onDone);
  const nowStep = { id: card.id, channel: card.channel, name: card.contact.name ?? "them", timezone: card.contact.timezone, scheduled_for: card.scheduled_for };
  const toneNow = gate.shown(body) ?? kept.read;

  useEffect(() => {
    let live = true;
    void openOutreachDraft(card.id).then((found) => live && setDetail(found), () => live && setDetail({ card, signals: [], touches: [], inputs: null }));
    return () => {
      live = false;
    };
    // Opening is once per card; the card's own fields change as it's edited.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [card.id]);

  // Studio's finished rewriting: its words replace what was showing.
  useEffect(() => {
    if (!dirty || card.drafting === false) {
      setSubject(card.subject ?? "");
      setBody(card.body ?? "");
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [card.body, card.subject]);

  const act = async (work: () => Promise<unknown>, fallback: string, done: () => void = onChanged) => {
    setBusy(true);
    try {
      if ((await work()) !== false) done();
    } catch (error) {
      toast.error(isApiError(error) ? error.message : fallback);
    } finally {
      setBusy(false);
    }
  };
  const save = async () => void (dirty && editable && (await editOutreachDraft(card.id, { subject, body })));
  // Send later: the same approval, with the time the rep picked. Every check runs when it's due.
  const approveFor = (at: Date) =>
    act(
      async () => {
        if (!watchtower.pass()) return false;
        await save();
        if ((dirty || card.edited) && !(await gate.pass(body)).go) return false;
        await approveOutreachDraftLater(card.id, { send_after: at.toISOString() });
        return true;
      },
      "It wasn't approved",
      onDone,
    );
  // Watchtower reads the rep's screen but will not send: approving then also copies the words and opens their LinkedIn for the rep to send; the step settles from what Watchtower reads.
  const sendYourself = isLinkedIn(card.channel) && watchtowerSends === false;
  const noOpen = sendYourself && lacksAddress(card); // no address: the card shows Find their LinkedIn and the paste box, and nothing "opens" until there is one
  const approve = () =>
    act(
      async () => {
        if (!watchtower.pass()) return false;
        await save();
        // A rep's own words are read when they press, and it holds once to show what it found.
        if ((dirty || card.edited) && !(await gate.pass(body)).go) return false;
        await approveOutreachDraft(card.id);
        if (sendYourself) void openTheirLinkedIn(card, body, onChanged);
        return true;
      },
      "It wasn't approved",
      onDone,
    );

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      // A, or ⌘/Ctrl+Enter even while typing (53.5).
      const saveAndNext = event.key === "Enter" && (event.metaKey || event.ctrlKey) && !event.altKey;
      const plainA = event.key.toLowerCase() === "a" && !event.metaKey && !event.ctrlKey && !event.altKey && !typing(event.target);
      if (!(saveAndNext || plainA) || document.querySelector('[role="dialog"]')) return;
      if (approvable && !busy && !noOpen) {
        event.preventDefault();
        void approve();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [approvable, busy, subject, body, noOpen]);

  return (
    <div className="flex flex-col gap-4 border-t border-line-subtle bg-surface px-4 py-3 md:flex-row">
      <Context card={card} detail={detail} readOnly={readOnly} onChanged={onChanged} onSkipped={onDone} />
      <div className="flex min-w-0 flex-1 flex-col gap-2">
        <MeetingNote card={card} readOnly={readOnly} onChanged={onDone} />
        {card.sending_from ? <SendingFrom from={card.sending_from} /> : null}
        <FromPicker card={card} readOnly={readOnly} onChanged={onChanged} />
        {card.error ? <p className="text-xs break-words text-danger">{card.error}</p> : null}
        {card.status === "held" && card.hold_reason ? <p className="text-xs break-words text-warning">{card.hold_reason}</p> : null}
        {card.drafting ? <p className="text-sm text-fg-muted">Studio's writing this. It appears here when it's done.</p> : null}
        {card.channel === "call_task" ? (
          !readOnly && card.status === "draft" && !fitHeld ? (
            <div className="flex flex-wrap items-center gap-3">
              <Button size="sm" variant="primary" data-tour="draft-call" onClick={onCall}>
                <Phone aria-hidden className="size-3.5" /> Call
              </Button>
              <EditDetailsLink prospectId={card.contact.id} />
            </div>
          ) : null
        ) : (
          <>
            {card.channel === "email" && card.thread === "new" ? (
              <Field label="Subject">
                <Input value={subject} readOnly={!editable} maxLength={500} onChange={(event) => setSubject(event.target.value)} onBlur={() => void act(save, "Your changes didn't save")} />
              </Field>
            ) : card.channel === "email" || card.channel === "reply_email" ? (
              <p className="text-xs text-fg-muted">Replies in the same thread.</p>
            ) : null}
            <div className="relative">
              <Field label={card.channel === "linkedin_connect" ? `Connection note (${body.length}/${CONNECT_LIMIT})` : "Message"} hint={card.body === null && !card.drafting && editable ? "No draft yet. Studio writes it the night before it's due, or you can write your own." : undefined}>
                {isLinkedIn(card.channel) ? (
                  <Textarea data-tour="draft-body" rows={messageRows(body, 8)} value={body} readOnly={!editable} className={editable && body ? "pb-9" : undefined} onChange={(event) => setBody(event.target.value)} onBlur={() => void act(save, "Your changes didn't save")} />
                ) : (
                  <MessageEditor data-tour="draft-body" aria-label="Message" value={body} readOnly={!editable} onChange={setBody} onBlur={() => void act(save, "Your changes didn't save")} />
                )}
              </Field>
              {editable && body && isLinkedIn(card.channel) ? (
                // Inside the box, at its foot. A connection request can go with no note at all.
                <Button size="sm" variant="ghost" className="absolute right-1 bottom-1" disabled={busy} onClick={() => {
                  setBody("");
                  void act(() => editOutreachDraft(card.id, { subject, body: "" }), "Your changes didn't save");
                }}>
                  <X aria-hidden className="size-3.5" /> Clear
                </Button>
              ) : null}
            </div>
            <SignedWith signature={card.sending_from?.signature} />
            {editable && !dirty ? (
              <MessageCheckBox
                check={card.message_check}
                tone={{ reading: kept.reading || gate.reading, flags: toneNow?.flags, note: toneNow?.note }}
                onTake={(text) => {
                  setBody(text);
                  void act(() => editOutreachDraft(card.id, { subject, body: text }), "Your changes didn't save");
                }}
              />
            ) : null}
            {card.ps_line ? <p className="text-sm break-words text-fg-muted">{card.ps_line}</p> : null}
            {card.status === "draft" && card.send_note ? <p className="rounded-md border border-line bg-surface-overlay px-3 py-2 text-sm text-fg">{card.send_note}</p> : null}
          </>
        )}
        {card.channel === "call_task" ? null : (
          <TheirTime timezone={card.contact.timezone} prospectId={card.contact.id} goesAt={card.status === "scheduled" && card.channel !== "linkedin_connect" && card.channel !== "linkedin_message" ? card.scheduled_for : null} />
        )}
        <LinkedInProgressLine item={card} now={new Date()} />
        {card.send_after && card.status !== "sent" ? <p className="text-sm text-fg">You approved it for later: {goesOut(card.send_after).replace("Goes out at", "it goes at")}.</p> : null}
        {card.delivery_state === "needs_you" || card.delivery_state === "retrying" ? (
          <p role="status" className={cn("rounded-md px-3 py-2 text-sm text-fg", card.delivery_state === "needs_you" ? "bg-danger-soft" : "bg-warning-soft")}>
            {deliveryLine({ state: card.delivery_state, channel: card.channel, reason: card.delivery_reason, next_attempt_at: card.next_attempt_at, attempt: card.attempt, attempts_max: card.attempts_max })}
          </p>
        ) : null}
        {readOnly ? null : (
          <div className="flex flex-wrap items-center gap-1.5">
            {card.status !== "sent" && card.account ? <PauseCampaignButton enrollmentId={card.enrollment_id} name={card.contact.name} account={{ id: card.account.id, name: card.account.name }} scope="account" disabled={busy} onChanged={onDone} /> : null}
            {card.delivery_state === "needs_you" ? (
              <NeedsYouActions step={{ id: card.id, channel: card.channel, name: card.contact.name ?? "them", email: card.contact.email, linkedin_url: card.contact.linkedin_url, subject: card.subject, body: card.body, reason_code: card.reason_code }} onDone={onDone} skip={false} />
            ) : null}
            {editable ? (
              <>
                {(() => {
                  const approveButton = (
                    <Button size="sm" variant="primary" data-tour="draft-approve" disabled={busy || !approvable || noOpen} onClick={() => void approve()}>
                      {gate.anyway(body) ? "Approve anyway" : sendYourself ? "Approve and open link" : watchtowerOn && isLinkedIn(card.channel) ? "Approve: Watchtower sends it from your LinkedIn" : "Approve & next"} <Kbd>A</Kbd>
                    </Button>
                  );
                  if (noOpen) return <Tooltip content="There's no LinkedIn address to open yet. Find it or paste it below, then approve."><span>{approveButton}</span></Tooltip>;
                  return sendYourself && !gate.anyway(body) ? <Tooltip content="Approves this step, copies the message and opens their LinkedIn. The card says Waiting for Watchtower to confirm until Watchtower confirms it was sent.">{approveButton}</Tooltip> : approveButton;
                })()}
                {card.channel === "email" || card.channel === "reply_email" ? (
                  <>
                    <Button size="sm" data-tour="draft-send-now" disabled={busy || !approvable} onClick={() => sendNow.send(nowStep, true)}>
                      Approve and send now
                    </Button>
                    <SendLater tour="draft-send-later" loadSlots={(tz) => getSendSlots(card.id, { tz })} theirZone={card.contact.timezone} disabled={busy || !approvable} onPick={(at) => approveFor(at)} />
                  </>
                ) : null}
                <Regenerate busy={busy} onGo={(instruction) => void act(() => regenerateOutreachDraft(card.id, { instruction: instruction || null }), "It couldn't be rewritten")} />
                {isLinkedIn(card.channel) && (!sendYourself || noOpen) ? <OpenLink card={card} words={body} before={save} onOpened={onChanged} /> : null}  {/* Approve and open link already does it */}
              </>
            ) : null}
            {(card.status === "approved" || card.status === "scheduled") && (card.delivery_state === "queued" || card.delivery_state === "retrying") && !isLinkedIn(card.channel) && card.send_via !== "personal" ? (
              <Button size="sm" disabled={busy || sendNow.busy} onClick={() => sendNow.send(nowStep)}>
                Send now
              </Button>
            ) : null}
            {(card.status === "approved" || card.status === "scheduled") && card.delivery_state !== "needs_you" ? (
              <>
                {card.watchtower === "Waiting" ? (
                  <>
                    <span className="text-xs text-fg-muted">{card.send_note ?? "Send this on LinkedIn yourself: Open link, send it, then press Mark sent. Watchtower checks that it went."}{card.linkedin_running === false ? " Watchtower hasn't been seen in 3 days: open Chrome with Watchtower so it can check." : ""}</span>
                    <OpenLink card={card} words={card.body ?? ""} onOpened={onChanged} />
                    {verifyMarkSent ? (
                      <MarkSentChecked draftId={card.id} disabled={busy} onDone={onDone} />
                    ) : (
                      <Button size="sm" variant="primary" disabled={busy} onClick={() => void act(() => markOutreachDraftSent(card.id, {}), "It wasn't marked sent", onDone)}>
                        Mark sent
                      </Button>
                    )}
                    {/* Back from Watchtower to a draft, then rewritten: it's approved again once it reads right. */}
                    <Regenerate busy={busy} onGo={(instruction) => void act(async () => {
                      await unapproveOutreachDraft(card.id);
                      await regenerateOutreachDraft(card.id, { instruction: instruction || null });
                    }, "It couldn't be rewritten")} />
                  </>
                ) : isLinkedIn(card.channel) ? (
                  <>
                    <OpenLink card={card} words={card.body ?? ""} onOpened={onChanged} />
                    {verifyMarkSent ? (
                      <MarkSentChecked draftId={card.id} disabled={busy} onDone={onDone} />
                    ) : (
                      <Button size="sm" variant="primary" disabled={busy} onClick={() => void act(() => markOutreachDraftSent(card.id, {}), "It wasn't marked sent", onDone)}>
                        Mark sent
                      </Button>
                    )}
                  </>
                ) : card.send_via === "personal" ? (
                  <>
                    <SendManually card={card} onOpened={onChanged} />
                    <Button size="sm" variant="primary" disabled={busy} onClick={() => void act(() => markOutreachDraftSent(card.id, {}), "It wasn't marked sent", onDone)}>
                      Mark sent
                    </Button>
                  </>
                ) : (
                  <>
                    <span className="text-xs text-fg-muted">
                      {card.scheduled_for && (card.status === "scheduled" || card.capacity_wait) ? `${goesOut(card.scheduled_for)}${(card.sending_from?.email ?? card.inbox_email) ? ` from ${card.sending_from?.email ?? card.inbox_email}` : ""}.${card.capacity_wait && card.send_note ? ` ${card.send_note}` : ""}` : (card.send_note ?? "Finding it a slot.")}
                    </span>
                    {card.capacity_wait ? <span data-tour="draft-send-manually"><SendManually card={card} onOpened={onChanged} /></span> : null}
                  </>
                )}
                <Button size="sm" variant="ghost" disabled={busy} onClick={() => void act(() => unapproveOutreachDraft(card.id), "It couldn't be cancelled")}>
                  Cancel
                </Button>
              </>
            ) : null}
            {card.status !== "sent" ? <PauseCampaignButton enrollmentId={card.enrollment_id} name={card.contact.name} account={card.account ? { id: card.account.id, name: card.account.name } : undefined} disabled={busy} onChanged={onDone} /> : null}
            {/* Rakesh, 4 Nov: no Skip or Discard on a card. Clear and Regenerate change the words; Pause and Mark not fit go to Annie. */}
            {card.status === "draft" && !fitHeld ? (
              <>
                {isLinkedIn(card.channel) && verifyMarkSent ? <MarkSentChecked draftId={card.id} disabled={busy} onDone={onDone} /> : card.channel === "linkedin_connect" && watchtowerOn ? <MarkConnectSent draftId={card.id} disabled={busy} onDone={onDone} /> : null}
                <Button size="sm" variant="ghost" disabled={busy} data-tour="draft-not-fit" onClick={() => setNotFit(true)}>
                  <Ban aria-hidden className="size-3.5" /> Mark not fit
                </Button>
              </>
            ) : null}
          </div>
        )}
      </div>
      {watchtower.notice}
      {sendNow.notice}
      {notFit ? <RepNotAFitDialog person={{ id: card.contact.id, name: card.contact.name }} account={card.account ? { id: card.account.id, name: card.account.name } : null} onClose={() => setNotFit(false)} onDone={() => { setNotFit(false); onDone(); }} /> : null}
    </div>
  );
}
