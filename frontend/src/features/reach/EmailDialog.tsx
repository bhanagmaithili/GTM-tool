import { ExternalLink, Send } from "lucide-react";
import { useQuery } from "@tanstack/react-query";
import { useState, type MouseEvent } from "react";

import { sequenceStatusAfterEmail } from "@/features/calls/callRules";
import { useRefreshTouches } from "@/features/calls/useRefreshTouches";
import { EmailCheckBox } from "@/features/prospects/EmailCheckBox";
import { gmailDraft, MAX_GMAIL_BODY } from "@/features/prospects/links";
import { getOneOffFrom, sendOneOff } from "@/shared/api/generated/outreach/outreach";
import { useGetProspect, useGetProspectReach } from "@/shared/api/generated/prospects/prospects";
import { createActivity, saveEmailLog } from "@/shared/api/legacyCalls";
import { gmailConnectUrl, sendEmail, type EmailSend } from "@/shared/api/legacyWork";
import { useMe } from "@/shared/session/me";
import { Button, Dialog, Field, Input, MessageEditor, toast } from "@/shared/ui";
import { FromPick } from "./FromPick";
import { GuardFooter } from "./GuardFooter";
import { MessageCheckBox } from "./MessageCheckBox";
import { SendingFrom, SignedWith } from "./SendingFrom";
import { useOwnMailbox } from "./useOwnMailbox";
import { useMessageCheck } from "./useMessageCheck";
import { useToneGate } from "./useToneGate";
import { theirClock } from "@/shared/lib/zones";
import { TheirTime, TheirTimes } from "./TheirTime";
import { useWatchtowerGate } from "./WatchtowerUpdate";
import { useCloseGuard, type EmailTarget } from "./reach";

const list = (addresses: string) => addresses.split(",").map((address) => address.trim()).filter(Boolean);
const message = (error: unknown, fallback: string) => (error instanceof Error && error.message ? error.message : fallback);
const includes = (addresses: string, one: string | null | undefined) => Boolean(one) && list(addresses.toLowerCase()).includes((one as string).toLowerCase());

/** Write an email and send it from your own Gmail, or carry it to Gmail. It lands on their timeline; nothing goes until you press Send. */
export function EmailDialog({ target, onClose }: { target: EmailTarget; onClose: () => void }) {
  const prospectId = target.prospectId ?? "";
  const known = Boolean(prospectId);
  const { data: me } = useMe();
  const prospect = useGetProspect(prospectId, { query: { enabled: known } });
  const reach = useGetProspectReach(prospectId, { query: { enabled: known, staleTime: 30_000 } });
  const mailbox = useOwnMailbox();
  const refresh = useRefreshTouches();
  const p = prospect.data;
  const [typedTo, setTo] = useState<string | null>(null);
  const [cc, setCc] = useState(target.cc ?? "");
  const [subject, setSubject] = useState(target.subject ?? "");
  const [body, setBody] = useState(target.body ?? "");
  const [sending, setSending] = useState(false);
  const [failed, setFailed] = useState<string | null>(null);
  // The server said no to who it's addressed to: no Send and no Gmail, until the address changes.
  const [refused, setRefused] = useState(false);
  const [opened, setOpened] = useState(false);
  const [askLate, setAskLate] = useState(false);
  const to = typedTo ?? target.to ?? p?.email ?? "";

  const readOnly = Boolean(me?.impersonated_by);
  const stopped = reach.data && !reach.data.email.live ? reach.data.email.reason : null;
  const { connected } = mailbox;
  // The From (Rakesh, 12 Nov): the rep's own mailbox unless they pick one of their outreach inboxes or aliases. Not on a deal's email or a reply in a
  // thread, which stay on the mailbox that holds them; someone on a live deal has no choice either, and the server says so.
  const pickable = known && !readOnly && !target.dealId && !target.threadId && !target.reply;
  const fromOptions = useQuery({ queryKey: ["one-off-from", prospectId], queryFn: () => getOneOffFrom({ contact_id: prospectId }), enabled: pickable, staleTime: 30_000 });
  const [fromInbox, setFromInbox] = useState<string | null>(null);
  const choices = fromOptions.data?.choices ?? [];
  const chosen = choices.find((choice) => choice.inbox_id === fromInbox && choice.usable) ?? null;
  // An outreach inbox writes to the person's own address only, as a campaign does.
  const theirsAlone = list(to).length === 1 && includes(to, p?.email) && !cc.trim();
  const canSend = chosen ? true : mailbox.canSend;
  const reads = useMessageCheck(body, "email", target.prospectId, !readOnly && !stopped);
  const tone = useToneGate("email", target.prospectId);
  const watchtower = useWatchtowerGate();
  const ready = to.trim() && subject.trim() && body.trim();
  const dirty = !opened && body !== (target.body ?? "") && Boolean(body.trim());
  const guard = useCloseGuard(dirty, onClose);
  // The address's own warning, only when there's something to say about the address this is going to.
  const check = p?.email_check;
  const flagged = Boolean(check && includes(to, p?.email) && (check.doubts?.length || (check.state && check.state !== "none")));
  const name = target.name ?? p?.name;
  const title = target.reply ? (name ? `Reply to ${name}` : "Reply") : name ? `Email ${name}` : "New email";
  const description = readOnly ? "You're viewing as someone else, so this is read-only." : canSend && !stopped ? "It goes on their timeline." : undefined;

  const late = known && list(to).length <= 1 ? theirClock(p?.their_timezone ?? p?.timezone) : null;
  // After hours where they are, it asks first (spec 43.1). It never stops a send.
  const send = async (afterHoursOk = false) => {
    if (!watchtower.pass()) return;
    if (late?.afterHours && !afterHoursOk) {
      setAskLate(true);
      return;
    }
    setAskLate(false);
    setSending(true);
    setFailed(null);
    const read = await tone.pass(body);
    if (!read.go) {
      setSending(false);
      return;
    }
    const email: EmailSend = {
      to: to.trim(),
      subject: subject.trim(),
      body,
      ...(target.dealId ? { deal_id: target.dealId } : {}),
      // If they changed the address, the server works out whose timeline it belongs on.
      ...(known && includes(to, p?.email) ? { contact_id: prospectId } : {}),
      ...(cc.trim() ? { cc: cc.trim() } : {}),
      ...(target.threadId ? { thread_id: target.threadId } : {}),
      ...(target.inReplyTo ? { in_reply_to: target.inReplyTo, references: target.inReplyTo } : {}),
    };
    try {
      if (chosen) {
        const went = await sendOneOff({ inbox_id: chosen.inbox_id, contact_id: prospectId, subject: subject.trim(), body });
        toast.success("Email sent", { description: `It went from ${went.from_email} to ${to.trim()}, and it's on their timeline. ${went.left_today} left on that inbox today.${read.didntRun ? " The tone read didn't run." : ""}` });
      } else {
        await sendEmail(email);
        toast.success("Email sent", { description: `It went from your Gmail to ${to.trim()}, and it's on their timeline.${read.didntRun ? " The tone read didn't run." : ""}` });
      }
      refresh({ prospectId: known ? prospectId : null, dealId: target.dealId });
      target.onSent?.();
      onClose();
    } catch (error) {
      const words = message(error, "The email didn't send, so nothing went to them.");
      setFailed(words);
      setRefused(words.startsWith("Not sent"));
    } finally {
      setSending(false);
    }
  };

  const openInGmail = (event: MouseEvent) => {
    if (!watchtower.pass()) {
      event.preventDefault();
      return;
    }
    setOpened(true);
    if (body.length > MAX_GMAIL_BODY) toast.warning("Only the first 6,000 characters carried over to Gmail");
  };

  // Gmail can't see it from here, so the rep says it went. Only with no connected Gmail: a connected one logs it by itself.
  const markSent = async () => {
    setSending(true);
    const now = new Date().toISOString();
    try {
      await saveEmailLog(prospectId, { status: "sent", last_at: now, count: 1 }, sequenceStatusAfterEmail("sent", p?.sequence_status ?? null));
      await createActivity({
        type: "email",
        source: "manual",
        content: `Sent: ${subject.trim() || body.trim().slice(0, 200)} (${name ?? to})`,
        contact_id: prospectId,
        ...(target.dealId ? { deal_id: target.dealId } : {}),
        event_metadata: { event_type: "manual_email_logged", email_status: "sent", logged_at: now },
      });
      toast.success("Email logged", { description: "You sent it from Gmail. It's on their timeline." });
      refresh({ prospectId, dealId: target.dealId });
      onClose();
    } catch (error) {
      setFailed(message(error, "It wasn't logged"));
    } finally {
      setSending(false);
    }
  };

  const connect = async () => {
    try {
      window.location.assign((await gmailConnectUrl()).url);
    } catch (error) {
      toast.error(message(error, "Couldn't start the Gmail connection"));
    }
  };

  const footer = guard.asking ? (
    <GuardFooter onDiscard={guard.discard} onKeep={guard.keep} />
  ) : readOnly || stopped ? (
    <Button onClick={onClose}>Close</Button>
  ) : (
    <>
      {refused ? null : (
        <Button asChild variant="ghost" className="mr-auto">
          <a href={gmailDraft({ to: list(to), cc: list(cc), subject, body })} target="_blank" rel="noreferrer" onClick={openInGmail}>
            Open in Gmail <ExternalLink aria-hidden />
          </a>
        </Button>
      )}
      <Button variant="ghost" onClick={guard.close}>
        {opened ? "Close" : "Cancel"}
      </Button>
      {opened && mailbox.loaded && !connected && known ? (
        <Button variant={canSend ? "secondary" : "primary"} loading={sending} onClick={() => void markSent()}>
          Mark sent
        </Button>
      ) : null}
      {canSend ? (
        <Button variant="primary" disabled={!ready || refused || Boolean(reads?.stops.length) || (known && reach.isPending) || Boolean(chosen && !theirsAlone)} loading={sending} onClick={() => void send()}>
          <Send /> {tone.reading ? "Reading the tone…" : tone.anyway(body) ? "Send anyway" : "Send"}
        </Button>
      ) : null}
    </>
  );

  return (
    <Dialog open onOpenChange={(next) => !next && !sending && guard.close()} title={title} description={description} aside={
      mailbox.from && !stopped && !readOnly ? (
        choices.length ? (
          <FromPick own={mailbox.from.email} choices={choices} value={chosen?.inbox_id ?? null} onChange={setFromInbox} disabled={sending} />
        ) : (
          <SendingFrom from={fromOptions.data?.own_only ? { ...mailbox.from, note: mailbox.from.note ?? fromOptions.data.own_only } : mailbox.from} />
        )
      ) : null
    } className="w-[min(44rem,calc(100vw-2rem))]" footer={footer}>
      {stopped ? (
        <p role="alert" className="rounded-md bg-warning-soft px-3 py-2 text-sm text-fg">
          {stopped} Nothing can be sent to them from the CRM.
        </p>
      ) : (
        <div className="flex flex-col gap-3">
          {reach.data?.note ? <p className="rounded-md bg-surface-overlay px-3 py-2 text-sm text-fg-muted">{reach.data.note}</p> : null}
          {readOnly ? null : list(to).length > 1 || !known ? <TheirTimes emails={list(to)} /> : <TheirTime timezone={p?.their_timezone ?? p?.timezone} prospectId={prospectId} />}
          {mailbox.loaded && !canSend && !readOnly ? (
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-md bg-surface-overlay px-3 py-2 text-sm text-fg">
              <span>{connected ? "Your Gmail isn't allowed to send from the CRM yet." : "Your Gmail isn't connected, so this can't send from here."} You can still open it in Gmail.</span>
              <Button size="xs" onClick={() => void connect()}>
                {connected ? "Allow Gmail to send" : "Connect Gmail"}
              </Button>
            </div>
          ) : null}
          {chosen && !theirsAlone ? (
            <p role="alert" className="rounded-md bg-warning-soft px-3 py-2 text-sm text-fg">
              From an outreach inbox it goes to their own address only, with no CC. Put their address back and clear the CC, or choose your own email.
            </p>
          ) : null}
          {failed ? (
            <p role="alert" className="rounded-md bg-warning-soft px-3 py-2 text-sm break-words text-fg">
              {failed}
            </p>
          ) : null}
          {opened ? (
            <p role="status" className="rounded-md bg-surface-overlay px-3 py-2 text-sm text-fg">
              {connected
                ? "Sent it from Gmail? It lands on their timeline by itself within about 10 minutes."
                : known
                  ? "Your Gmail isn't connected, so the CRM can't see what you send there. Once it's gone, mark it sent."
                  : "Your Gmail isn't connected, so the CRM won't see this email."}
            </p>
          ) : null}
          {target.said ? <p className="line-clamp-4 rounded-md border border-line px-3 py-2 text-sm whitespace-pre-wrap text-fg-muted">{target.said}</p> : null}
          {flagged && p?.email_check ? (
            <EmailCheckBox contactId={p.id} check={p.email_check} sendable={p.email_sendable} readOnly={readOnly} onChanged={() => void prospect.refetch()} />
          ) : null}
          <fieldset disabled={readOnly || sending} className="flex flex-col gap-3">
            <Field label="To">
              <Input
                value={to}
                onChange={(event) => {
                  setTo(event.target.value);
                  setRefused(false);
                }}
                placeholder="name@company.com"
              />
            </Field>
            <Field label="CC" hint={target.dealId ? "Comma-separated. Keep the deal's address on so the thread stays mapped to it." : undefined}>
              <Input
                value={cc}
                onChange={(event) => {
                  setCc(event.target.value);
                  setRefused(false);
                }}
              />
            </Field>
            <Field label="Subject">
              <Input value={subject} onChange={(event) => setSubject(event.target.value)} />
            </Field>
            <Field label="Message">
              <MessageEditor minRows={10} aria-label="Message" value={body} onChange={setBody} />
            </Field>
              <SignedWith signature={chosen ? chosen.signature : mailbox.from?.signature} />
          </fieldset>
          <MessageCheckBox check={reads} onTake={setBody} tone={{ reading: tone.reading, flags: tone.shown(body)?.flags, note: tone.shown(body)?.note }} />
        </div>
      )}
      {watchtower.notice}
      {askLate && late ? (
        <Dialog
          open
          onOpenChange={(next) => !next && setAskLate(false)}
          title="Send now anyway?"
          footer={
            <>
              <Button variant="ghost" onClick={() => setAskLate(false)}>
                Not now
              </Button>
              <Button variant="primary" onClick={() => void send(true)}>
                Send now
              </Button>
            </>
          }
        >
          <p className="text-sm text-fg">
            It's {late.time} for {name ?? "them"} ({late.region}). Send now anyway?
          </p>
        </Dialog>
      ) : null}
    </Dialog>
  );
}
