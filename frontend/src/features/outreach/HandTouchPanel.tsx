import { Copy, ExternalLink } from "lucide-react";
import { useState } from "react";

import type { DraftCard } from "@/shared/api/generated/model";
import { editOutreachDraft, markOutreachDraftSent, skipOutreachDraft } from "@/shared/api/generated/outreach/outreach";
import { isApiError } from "@/shared/api/http";
import { Button, Field, Textarea, toast } from "@/shared/ui";
import { WHATSAPP_TAB, whatsappWebHref } from "./handTouch";

const COPY: Record<string, { label: string; how: string }> = {
  whatsapp: { label: "Message", how: "Send this on WhatsApp yourself, then press Mark sent." },
  imessage: { label: "Message", how: "Send this from your own phone as an iMessage, then press Mark sent." },
  video_pitch: { label: "Talking points and the message to send with it", how: "Record and send the video yourself, then press Mark sent." },
};

interface Props {
  card: DraftCard;
  readOnly: boolean;
  onDone: () => void;
}

/** A WhatsApp, iMessage or video pitch step on Review & send (Rakesh, 14 Nov): the step's message to copy, Open WhatsApp, and Mark sent.
 * The CRM sends nothing and checks nothing: Mark sent is the rep's word, and it moves the campaign to its next step. */
export function HandTouchPanel({ card, readOnly, onDone }: Props) {
  const [text, setText] = useState(card.body ?? "");
  const [busy, setBusy] = useState(false);
  const open = !readOnly && card.status === "draft";
  const copy = COPY[card.channel] ?? COPY.whatsapp;
  const link = card.channel === "whatsapp" ? whatsappWebHref(card.contact.phone, text) : null;

  const act = async (work: () => Promise<unknown>, failed: string, done?: string) => {
    setBusy(true);
    try {
      await work();
      if (done) toast.success(done);
      onDone();
    } catch (error) {
      toast.error(isApiError(error) ? error.message : failed);
    } finally {
      setBusy(false);
    }
  };
  const copyIt = async () => {
    try {
      await navigator.clipboard.writeText(text);
      toast.success("Copied");
    } catch {
      toast.error("It couldn't be copied. Select the text and copy it yourself.");
    }
  };
  const markSent = () =>
    act(async () => {
      // What they changed before sending is what's logged.
      if (text !== (card.body ?? "")) await editOutreachDraft(card.id, { subject: null, body: text });
      await markOutreachDraftSent(card.id, {});
    }, "It wasn't marked sent", "Marked sent");

  return (
    <div className="flex flex-col gap-3 border-t border-line-subtle px-3 py-3" data-tour="hand-touch">
      <p className="text-sm text-fg-muted">
        {card.contact.phone ? <span className="text-fg">{card.contact.phone}</span> : card.channel === "video_pitch" ? null : <span className="text-warning">No phone number on file.</span>}
        {card.contact.phone ? " · " : null}
        {card.status === "sent" ? "You marked this sent." : copy.how}
      </p>
      <Field label={copy.label}>
        <Textarea rows={Math.min(12, Math.max(4, text.split("\n").length + 1))} value={text} readOnly={!open} onChange={(event) => setText(event.target.value)} />
      </Field>
      {open ? (
        <div className="flex flex-wrap items-center justify-between gap-2">
          <span className="text-xs text-fg-muted">The CRM doesn't send this or check it. Mark sent is your word.</span>
          <span className="flex flex-wrap gap-1.5">
            <Button size="sm" variant="ghost" disabled={busy} onClick={() => void act(() => skipOutreachDraft(card.id), "It wasn't skipped", "Skipped")}>
              Skip
            </Button>
            <Button size="sm" variant="secondary" disabled={!text.trim()} onClick={() => void copyIt()}>
              <Copy aria-hidden /> Copy message
            </Button>
            {link ? (
              <Button size="sm" variant="secondary" onClick={() => window.open(link, WHATSAPP_TAB)}>
                <ExternalLink aria-hidden /> Open WhatsApp
              </Button>
            ) : null}
            <Button size="sm" variant="primary" loading={busy} onClick={() => void markSent()}>
              Mark sent
            </Button>
          </span>
        </div>
      ) : null}
    </div>
  );
}
