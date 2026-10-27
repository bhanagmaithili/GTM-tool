import { Copy, ExternalLink, Send } from "lucide-react";
import { useState } from "react";

import { sendEmail, type EmailSend } from "@/shared/api/legacyWork";
import { Button, Dialog, Field, Input, Textarea, toast } from "@/shared/ui";

export interface Draft {
  to: string;
  cc: string;
  subject: string;
  body: string;
  threadId?: string;
  inReplyTo?: string;
}

interface Props {
  draft: Draft;
  dealId: string;
  /** Your Gmail can send: otherwise the draft is copied or opened in your mail app. */
  canSend: boolean;
  onClose: () => void;
  onSent: () => void;
}

/** Write a reply or a new email; it goes from your own Gmail and lands on the deal. */
export function EmailComposer({ draft: initial, dealId, canSend, onClose, onSent }: Props) {
  const [draft, setDraft] = useState(initial);
  const [sending, setSending] = useState(false);
  const ready = draft.to.trim() && draft.subject.trim() && draft.body.trim();

  const send = async () => {
    setSending(true);
    const email: EmailSend = {
      to: draft.to.trim(),
      subject: draft.subject.trim(),
      body: draft.body,
      deal_id: dealId,
      ...(draft.cc.trim() ? { cc: draft.cc.trim() } : {}),
      ...(draft.threadId ? { thread_id: draft.threadId } : {}),
      ...(draft.inReplyTo ? { in_reply_to: draft.inReplyTo, references: draft.inReplyTo } : {}),
    };
    try {
      await sendEmail(email);
      toast.success("Email sent", { description: "It's on the deal's timeline." });
      onSent();
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "The email didn't send");
    } finally {
      setSending(false);
    }
  };

  const text = `To: ${draft.to}\n${draft.cc ? `CC: ${draft.cc}\n` : ""}Subject: ${draft.subject}\n\n${draft.body}`;
  const mailto = `mailto:${encodeURIComponent(draft.to)}?${new URLSearchParams({ ...(draft.cc ? { cc: draft.cc } : {}), subject: draft.subject, body: draft.body }).toString().replace(/\+/g, "%20")}`;
  return (
    <Dialog
      open
      side="right"
      onOpenChange={(open) => !open && !sending && onClose()}
      title={draft.threadId ? "Reply" : "New email"}
      description={canSend ? "Sent from your own Gmail, in the same thread when replying." : "Your Gmail can't send from the CRM yet: copy the draft or open it in your mail app."}
      footer={
        <>
          <Button variant="ghost" className="mr-auto" onClick={() => void navigator.clipboard.writeText(text).then(() => toast.success("Draft copied"))}>
            <Copy /> Copy
          </Button>
          <Button asChild variant="ghost">
            <a href={mailto}>
              <ExternalLink /> Mail app
            </a>
          </Button>
          {canSend ? (
            <Button variant="primary" disabled={!ready} loading={sending} onClick={() => void send()}>
              <Send /> Send
            </Button>
          ) : null}
        </>
      }
    >
      <div className="flex flex-col gap-3">
        <Field label="To">
          <Input value={draft.to} onChange={(event) => setDraft({ ...draft, to: event.target.value })} placeholder="name@company.com" />
        </Field>
        <Field label="CC" hint="Comma-separated. Keep the deal's address on so the thread stays mapped to it.">
          <Input value={draft.cc} onChange={(event) => setDraft({ ...draft, cc: event.target.value })} />
        </Field>
        <Field label="Subject">
          <Input value={draft.subject} onChange={(event) => setDraft({ ...draft, subject: event.target.value })} />
        </Field>
        <Field label="Message">
          <Textarea rows={14} value={draft.body} onChange={(event) => setDraft({ ...draft, body: event.target.value })} />
        </Field>
      </div>
    </Dialog>
  );
}
