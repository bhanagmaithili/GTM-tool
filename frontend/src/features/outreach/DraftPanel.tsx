import { Copy, ExternalLink, Phone, RefreshCw, SkipForward, Trash2 } from "lucide-react";
import { useEffect, useState } from "react";

import type { DraftCard, DraftDetail } from "@/shared/api/generated/model";
import {
  approveOutreachDraft, discardOutreachDraft, editOutreachDraft, markOutreachDraftSent, openOutreachDraft, regenerateOutreachDraft, retryOutreachDraft, skipOutreachDraft, unapproveOutreachDraft,
} from "@/shared/api/generated/outreach/outreach"; // prettier-ignore
import { isApiError } from "@/shared/api/http";
import { formatDateTime, formatRelative } from "@/shared/lib/format";
import { Button, Field, Input, Kbd, Popover, PopoverContent, PopoverTrigger, Skeleton, Textarea, toast } from "@/shared/ui";
import { MessageCheckBox } from "@/features/reach/MessageCheckBox";
import { CONNECT_LIMIT, messageRows } from "@/features/reach/reach";
import { SendingFrom } from "@/features/reach/SendingFrom";
import { EmailCheckBox } from "../prospects/EmailCheckBox";
import { PauseCampaignButton } from "./PauseCampaignButton";
import { roleLabel } from "./roleLabel";
import { SendManually } from "./SendManually";

const TOUCH_LABEL: Record<string, string> = { email: "Email", call: "Call", linkedin: "LinkedIn", whatsapp: "WhatsApp", sms: "Text" };
const isLinkedIn = (channel: string) => channel === "linkedin_connect" || channel === "linkedin_message" || channel === "reply_linkedin";
const typing = (target: EventTarget | null) => target instanceof HTMLElement && (target.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName));

function Context({ card, detail, readOnly, onChanged, onSkipped }: { card: DraftCard; detail: DraftDetail | null; readOnly: boolean; onChanged: () => void; onSkipped: () => void }) {
  const role = roleLabel(card.contact.buying_role);
  const check = card.contact.email_check;
  return (
    <div className="flex min-w-0 flex-col gap-3 text-xs text-fg-muted md:w-64 md:shrink-0">
      <div data-tour="draft-why">
        <p className="font-medium text-fg">Who</p>
        {role ? <p>{role}</p> : null}
        {card.contact.why_this_person ? <p className="mt-0.5 break-words text-fg">{card.contact.why_this_person}</p> : null}
        {card.contact.email ? <p className="mt-0.5 break-all">{card.contact.email}</p> : null}
        {card.contact.email && !card.contact.email_sendable && !check?.doubts?.length ? <p className="text-danger">Do not send: not graded A or B, or it bounced.</p> : null}
        {check ? <EmailCheckBox contactId={card.contact.id} check={check} sendable={card.contact.email_sendable} readOnly={readOnly} onChanged={onChanged} onSkipped={onSkipped} /> : null}
      </div>
      {card.goal ? (
        <div>
          <p className="font-medium text-fg">This step</p>
          <p className="break-words">{card.goal}</p>
          <p>{card.sequence_name}</p>
        </div>
      ) : null}
      {detail === null ? <Skeleton className="h-16" /> : null}
      {detail?.signals.length ? (
        <div>
          <p className="font-medium text-fg">Signals</p>
          <ul className="flex flex-col gap-0.5">
            {detail.signals.map((signal, index) => (
              <li key={index} className="break-words">
                {String(signal.detail ?? signal.type ?? "")}
              </li>
            ))}
          </ul>
        </div>
      ) : null}
      {detail?.touches.length ? (
        <div>
          <p className="font-medium text-fg">Earlier touches</p>
          <ul className="flex flex-col gap-0.5">
            {detail.touches.map((touch, index) => (
              <li key={index} className="break-words">
                {TOUCH_LABEL[String(touch.channel)] ?? String(touch.channel)} {touch.direction === "in" ? "from them" : "from us"}
                {touch.date ? `, ${formatRelative(String(touch.date), new Date())}` : ""}
                {touch.subject ? `: ${String(touch.subject)}` : ""}
              </li>
            ))}
          </ul>
        </div>
      ) : null}
    </div>
  );
}

function Regenerate({ busy, onGo }: { busy: boolean; onGo: (instruction: string) => void }) {
  const [open, setOpen] = useState(false);
  const [instruction, setInstruction] = useState("");
  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger asChild>
        <Button size="sm" disabled={busy}>
          <RefreshCw aria-hidden className="size-3.5" /> Regenerate
        </Button>
      </PopoverTrigger>
      <PopoverContent side="top" className="flex w-72 flex-col gap-2 p-3">
        <Field label="What should change?" hint="For example: shorter, or mention their TSIA talk.">
          <Input value={instruction} maxLength={1000} onChange={(event) => setInstruction(event.target.value)} />
        </Field>
        <Button
          size="sm"
          variant="primary"
          onClick={() => {
            setOpen(false);
            onGo(instruction);
            setInstruction("");
          }}
        >
          Rewrite it
        </Button>
      </PopoverContent>
    </Popover>
  );
}

interface Props {
  card: DraftCard;
  readOnly: boolean;
  onDone: () => void;
  onChanged: () => void;
  onCall: () => void;
  watchtowerOn?: boolean;
}

/** A step opened: what it's for and who it's to on one side, the words on the other, and everything a rep can do with them. */
export function DraftPanel({ card, readOnly, onDone, onChanged, onCall, watchtowerOn }: Props) {
  const [detail, setDetail] = useState<DraftDetail | null>(null);
  const [subject, setSubject] = useState(card.subject ?? "");
  const [body, setBody] = useState(card.body ?? "");
  const [busy, setBusy] = useState(false);
  const editable = !readOnly && card.status === "draft" && card.channel !== "call_task" && !card.drafting;
  const dirty = subject !== (card.subject ?? "") || body !== (card.body ?? "");
  // What's typed but not saved yet is checked when it's saved, and again by the server at Approve.
  const held = !dirty && Boolean(card.message_check?.stops.length);
  const approvable = editable && !held && (card.channel === "linkedin_connect" || body.trim().length > 0);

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
      await work();
      done();
    } catch (error) {
      toast.error(isApiError(error) ? error.message : fallback);
    } finally {
      setBusy(false);
    }
  };
  const save = async () => {
    if (dirty && editable) await editOutreachDraft(card.id, { subject, body });
  };
  const approve = () =>
    act(
      async () => {
        await save();
        await approveOutreachDraft(card.id);
      },
      "It wasn't approved",
      onDone,
    );

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key.toLowerCase() !== "a" || event.metaKey || event.ctrlKey || event.altKey || typing(event.target) || document.querySelector('[role="dialog"]')) return;
      if (approvable && !busy) {
        event.preventDefault();
        void approve();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [approvable, busy, subject, body]);

  const copyAndOpen = async () => {
    await navigator.clipboard?.writeText(card.body ?? "").catch(() => undefined);
    if (card.contact.linkedin_url) window.open(card.contact.linkedin_url, "_blank", "noopener,noreferrer");
    toast.success("Copied", { description: "Paste it into LinkedIn, then mark it sent here." });
  };

  return (
    <div className="flex flex-col gap-4 border-t border-line-subtle bg-surface px-4 py-3 md:flex-row">
      <Context card={card} detail={detail} readOnly={readOnly} onChanged={onChanged} onSkipped={onDone} />
      <div className="flex min-w-0 flex-1 flex-col gap-2">
        {card.sending_from ? <SendingFrom from={card.sending_from} /> : null}
        {card.error ? <p className="text-xs break-words text-danger">{card.error}</p> : null}
        {card.status === "held" && card.hold_reason ? <p className="text-xs break-words text-warning">{card.hold_reason}</p> : null}
        {card.drafting ? <p className="text-sm text-fg-muted">Studio's writing this. It appears here when it's done.</p> : null}
        {card.channel === "call_task" ? (
          !readOnly && card.status === "draft" ? (
            <div>
              <Button size="sm" variant="primary" data-tour="draft-call" onClick={onCall}>
                <Phone aria-hidden className="size-3.5" /> Call
              </Button>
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
            <Field label={card.channel === "linkedin_connect" ? `Connection note (${body.length}/${CONNECT_LIMIT})` : "Message"} hint={card.body === null && !card.drafting && editable ? "No draft yet. Studio writes it the night before it's due, or you can write your own." : undefined}>
              <Textarea data-tour="draft-body" rows={messageRows(body, 8)} value={body} readOnly={!editable} onChange={(event) => setBody(event.target.value)} onBlur={() => void act(save, "Your changes didn't save")} />
            </Field>
            {editable && !dirty ? (
              <MessageCheckBox
                check={card.message_check}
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
        {readOnly ? null : (
          <div className="flex flex-wrap items-center gap-1.5">
            {editable ? (
              <>
                <Button size="sm" variant="primary" data-tour="draft-approve" disabled={busy || !approvable} onClick={() => void approve()}>
                  {watchtowerOn && isLinkedIn(card.channel) ? "Approve: Watchtower sends it from your LinkedIn" : "Approve & next"} <Kbd>A</Kbd>
                </Button>
                <Regenerate busy={busy} onGo={(instruction) => void act(() => regenerateOutreachDraft(card.id, { instruction: instruction || null }), "It couldn't be rewritten")} />
              </>
            ) : null}
            {card.status === "approved" || card.status === "scheduled" ? (
              <>
                {card.watchtower === "Waiting" ? (
                  <span className="text-xs text-fg-muted">{card.send_note ?? "Waiting for Watchtower to send it from your LinkedIn."}</span>
                ) : isLinkedIn(card.channel) ? (
                  <>
                    <Button size="sm" onClick={() => void copyAndOpen()}>
                      <Copy aria-hidden className="size-3.5" /> Copy and open <ExternalLink aria-hidden className="size-3" />
                    </Button>
                    <Button size="sm" variant="primary" disabled={busy} onClick={() => void act(() => markOutreachDraftSent(card.id), "It wasn't marked sent", onDone)}>
                      Mark sent
                    </Button>
                  </>
                ) : card.send_via === "personal" ? (
                  <>
                    <SendManually card={card} onOpened={onChanged} />
                    <Button size="sm" variant="primary" disabled={busy} onClick={() => void act(() => markOutreachDraftSent(card.id), "It wasn't marked sent", onDone)}>
                      Mark sent
                    </Button>
                  </>
                ) : (
                  <>
                    <span className="text-xs text-fg-muted">
                      {card.status === "scheduled" && card.scheduled_for ? `Goes ${formatDateTime(card.scheduled_for)}${(card.sending_from?.email ?? card.inbox_email) ? ` from ${card.sending_from?.email ?? card.inbox_email}` : ""}.` : (card.send_note ?? "Finding it a slot.")}
                    </span>
                    {card.capacity_wait ? <span data-tour="draft-send-manually"><SendManually card={card} onOpened={onChanged} /></span> : null}
                  </>
                )}
                <Button size="sm" variant="ghost" disabled={busy} onClick={() => void act(() => unapproveOutreachDraft(card.id), "It couldn't be cancelled")}>
                  Cancel
                </Button>
              </>
            ) : null}
            {card.status === "failed" ? (
              <Button size="sm" variant="primary" disabled={busy} onClick={() => void act(() => retryOutreachDraft(card.id), "It couldn't be tried again")}>
                <RefreshCw aria-hidden className="size-3.5" /> Try again
              </Button>
            ) : null}
            {card.status !== "sent" ? <PauseCampaignButton enrollmentId={card.enrollment_id} name={card.contact.name} account={card.account ? { id: card.account.id, name: card.account.name } : undefined} disabled={busy} onChanged={onDone} /> : null}
            {card.status === "draft" || card.status === "held" || card.status === "failed" ? (
              <>
                <Button data-tour="draft-skip" size="sm" variant="ghost" disabled={busy} onClick={() => void act(() => skipOutreachDraft(card.id), "It wasn't skipped", onDone)}>
                  <SkipForward aria-hidden className="size-3.5" /> Skip step
                </Button>
                {card.channel !== "call_task" && card.status !== "failed" ? (
                  <Button size="sm" variant="ghost" disabled={busy} onClick={() => void act(() => discardOutreachDraft(card.id), "It wasn't discarded")}>
                    <Trash2 aria-hidden className="size-3.5" /> Discard
                  </Button>
                ) : null}
              </>
            ) : null}
          </div>
        )}
      </div>
    </div>
  );
}
