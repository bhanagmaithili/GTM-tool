import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ChevronDown, ChevronRight, Mail, PenLine, Reply } from "lucide-react";
import { useState } from "react";

import { useReach, type EmailTarget } from "@/features/reach/reach";
import { EmailBody } from "@/features/timeline/EmailBody";
import { splitQuoted } from "@/features/timeline/emailText";
import { getListDealEmailsQueryKey, useListDealEmails } from "@/shared/api/generated/deals/deals";
import type { DealDetail, DealOptions, EmailMessage, EmailThread } from "@/shared/api/generated/model";
import { gmailConnectUrl, gmailStatus } from "@/shared/api/legacyWork";
import { formatDateTime, formatRelative } from "@/shared/lib/format";
import { useNow } from "@/shared/lib/useNow";
import { Button, EmptyState, ErrorState, Menu, MenuContent, MenuItem, MenuTrigger, Skeleton, toast } from "@/shared/ui";

function fill(text: string, deal: DealDetail): string {
  return text.replace(/\{account\}/g, deal.account?.name ?? "your team").replace(/\{ae\}/g, deal.owner?.name ?? "");
}

function Thread({ thread, now, onReply, focus }: { thread: EmailThread; now: Date; onReply: (message: EmailMessage) => void; focus?: string | null }) {
  const [open, setOpen] = useState(() => thread.messages.some((message) => message.id === focus));
  return (
    <li className="py-2.5">
      <button type="button" aria-expanded={open} onClick={() => setOpen(!open)} className="flex w-full items-start gap-2 text-left">
        {open ? <ChevronDown className="mt-0.5 size-4 shrink-0 text-fg-muted" /> : <ChevronRight className="mt-0.5 size-4 shrink-0 text-fg-muted" />}
        <span className="min-w-0 flex-1">
          <span className="block truncate font-medium text-fg">{thread.subject || "(no subject)"}</span>
          <span className="block text-xs text-fg-muted">
            {thread.messages.length} {thread.messages.length === 1 ? "message" : "messages"} · {formatRelative(thread.latest_at, now)}
            {thread.synced_by ? ` · from ${thread.synced_by}'s inbox` : ""}
          </span>
        </span>
      </button>
      {open ? (
        <ul className="mt-2 ml-6 flex flex-col gap-2">
          {thread.messages.map((message) => (
            <li
              key={message.id}
              ref={message.id === focus ? (node) => node?.scrollIntoView({ block: "center" }) : undefined}
              className={`rounded-md border p-2.5 text-sm ${message.id === focus ? "border-accent" : "border-line"}`}
            >
              <div className="flex flex-wrap items-center gap-1.5">
                <span className="font-medium text-fg">{message.private ? "Private mailbox" : (message.from_addr ?? "Unknown sender")}</span>
                <span className="text-xs text-fg-subtle" title={formatDateTime(message.at)}>
                  {formatRelative(message.at, now)}
                </span>
                <span className="flex-1" />
                {message.private ? null : (
                  <Button size="sm" variant="ghost" onClick={() => onReply(message)}>
                    <Reply /> Reply
                  </Button>
                )}
              </div>
              {message.ai_summary ? <p className="mt-1 text-fg">{message.ai_summary}</p> : null}
              {message.body || message.preview ? <EmailBody body={message.body ?? message.preview ?? ""} /> : null}
            </li>
          ))}
        </ul>
      ) : null}
    </li>
  );
}

/** The deal's email: threads from everyone's inbox, replies from yours, and starters for a new one. */
/** ``focus``: an email to open on arrival, e.g. the one a document came on. */
export function DealEmails({ deal, options, focus }: { deal: DealDetail; options: DealOptions | undefined; focus?: string | null }) {
  const now = useNow();
  const queryClient = useQueryClient();
  const threads = useListDealEmails(deal.id);
  const gmail = useQuery({ queryKey: ["gmail-status"], queryFn: gmailStatus, staleTime: 5 * 60_000 });
  const reachOut = useReach();
  const canSend = Boolean(gmail.data?.connected && gmail.data.has_send_scope);
  const firstContact = deal.stakeholders.find((person) => person.email)?.email ?? "";

  const reconnect = async () => {
    try {
      window.location.assign((await gmailConnectUrl()).url);
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Couldn't start the Gmail connection");
    }
  };

  // Whoever it's to, when they're on the deal: their stop rule and their timeline.
  const write = (draft: EmailTarget) =>
    reachOut.email({
      ...draft,
      dealId: deal.id,
      prospectId: deal.stakeholders.find((person) => person.email && person.email.toLowerCase() === draft.to?.toLowerCase())?.id,
      onSent: () => void queryClient.invalidateQueries({ queryKey: getListDealEmailsQueryKey(deal.id) }),
    });

  const reply = (message: EmailMessage, thread: EmailThread) =>
    write({
      reply: true,
      to: message.from_addr ?? "",
      cc: message.cc_addrs ?? "",
      subject: (message.subject ?? thread.subject ?? "").startsWith("Re:") ? (message.subject ?? "") : `Re: ${message.subject ?? thread.subject ?? ""}`,
      body: `\n\nOn ${formatDateTime(message.at)}, ${message.from_addr ?? "they"} wrote:\n> ${splitQuoted(message.body ?? message.preview ?? "").text.replace(/\n/g, "\n> ")}`,
      threadId: thread.thread_id,
      inReplyTo: message.message_id ?? undefined,
    });

  const compose = (template?: string) => {
    const [subject, ...rest] = fill(template ?? "", deal).split("\n");
    write({ to: firstContact, cc: "", subject: template ? subject : "", body: template ? rest.join("\n").replace(/^\n+/, "") : "" });
  };

  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center gap-2">
        <p className="flex-1 text-sm text-fg-muted">Threads from the team's connected mailboxes that involve this deal.</p>
        {gmail.data && !canSend ? (
          <Button size="sm" variant="ghost" onClick={() => void reconnect()}>
            <Mail /> {gmail.data.connected ? "Allow Gmail to send" : "Connect Gmail"}
          </Button>
        ) : null}
        <Menu>
          <MenuTrigger asChild>
            <Button size="sm" variant="primary">
              <PenLine /> New email
            </Button>
          </MenuTrigger>
          <MenuContent>
            <MenuItem onSelect={() => compose()}>Blank email</MenuItem>
            {(options?.email_templates ?? []).map((template) => (
              <MenuItem key={template.value} onSelect={() => compose(template.hint ?? "")}>
                {template.label}
              </MenuItem>
            ))}
          </MenuContent>
        </Menu>
      </div>
      {threads.isLoading ? (
        <Skeleton className="h-32" />
      ) : threads.error ? (
        <ErrorState title="Emails didn't load" action={<Button onClick={() => void threads.refetch()}>Retry</Button>} />
      ) : threads.data?.length ? (
        <ul className="divide-y divide-line-subtle">
          {threads.data.map((thread) => (
            <Thread key={thread.thread_id} thread={thread} now={now} focus={focus} onReply={(message) => reply(message, thread)} />
          ))}
        </ul>
      ) : (
        <EmptyState title="No email threads yet" description="Threads show up once someone with a connected Gmail emails a stakeholder or CCs the deal's address." />
      )}
    </div>
  );
}
