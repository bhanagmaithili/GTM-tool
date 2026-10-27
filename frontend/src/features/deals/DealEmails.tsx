import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ChevronDown, ChevronRight, Mail, PenLine, Reply } from "lucide-react";
import { useState } from "react";

import { getListDealEmailsQueryKey, useListDealEmails } from "@/shared/api/generated/deals/deals";
import type { DealDetail, DealOptions, EmailMessage, EmailThread } from "@/shared/api/generated/model";
import { gmailConnectUrl, gmailStatus } from "@/shared/api/legacyWork";
import { formatDateTime, formatRelative } from "@/shared/lib/format";
import { useNow } from "@/shared/lib/useNow";
import { Button, EmptyState, ErrorState, Menu, MenuContent, MenuItem, MenuTrigger, Skeleton, Tag, toast } from "@/shared/ui";
import { EmailComposer, type Draft } from "./EmailComposer";

function fill(text: string, deal: DealDetail): string {
  return text.replace(/\{account\}/g, deal.account?.name ?? "your team").replace(/\{ae\}/g, deal.owner?.name ?? "");
}

function Thread({ thread, now, onReply }: { thread: EmailThread; now: Date; onReply: (message: EmailMessage) => void }) {
  const [open, setOpen] = useState(false);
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
            <li key={message.id} className="rounded-md border border-line p-2.5 text-sm">
              <div className="flex flex-wrap items-center gap-1.5">
                <span className="font-medium text-fg">{message.from_addr ?? "Unknown sender"}</span>
                <span className="text-xs text-fg-subtle" title={formatDateTime(message.at)}>
                  {formatRelative(message.at, now)}
                </span>
                {message.intent ? <Tag color="purple">{message.intent}</Tag> : null}
                <span className="flex-1" />
                <Button size="sm" variant="ghost" onClick={() => onReply(message)}>
                  <Reply /> Reply
                </Button>
              </div>
              {message.ai_summary ? <p className="mt-1 text-fg">{message.ai_summary}</p> : null}
              {message.preview ? <p className="mt-1 line-clamp-4 whitespace-pre-wrap text-fg-muted">{message.preview}</p> : null}
            </li>
          ))}
        </ul>
      ) : null}
    </li>
  );
}

/** The deal's email: threads from everyone's inbox, replies from yours, and starters for a new one. */
export function DealEmails({ deal, options }: { deal: DealDetail; options: DealOptions | undefined }) {
  const now = useNow();
  const queryClient = useQueryClient();
  const threads = useListDealEmails(deal.id);
  const gmail = useQuery({ queryKey: ["gmail-status"], queryFn: gmailStatus, staleTime: 5 * 60_000 });
  const [draft, setDraft] = useState<Draft | null>(null);
  const canSend = Boolean(gmail.data?.connected && gmail.data.has_send_scope);
  const cc = deal.email_cc_address ?? "";
  const firstContact = deal.stakeholders.find((person) => person.email)?.email ?? "";

  const reconnect = async () => {
    try {
      window.location.assign((await gmailConnectUrl()).url);
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Couldn't start the Gmail connection");
    }
  };

  const reply = (message: EmailMessage, thread: EmailThread) =>
    setDraft({
      to: message.from_addr ?? "",
      cc: [message.cc_addrs, cc].filter(Boolean).join(", "),
      subject: (message.subject ?? thread.subject ?? "").startsWith("Re:") ? (message.subject ?? "") : `Re: ${message.subject ?? thread.subject ?? ""}`,
      body: `\n\nOn ${formatDateTime(message.at)}, ${message.from_addr ?? "they"} wrote:\n> ${(message.preview ?? "").replace(/\n/g, "\n> ")}`,
      threadId: thread.thread_id,
      inReplyTo: message.message_id ?? undefined,
    });

  const compose = (template?: string) => {
    const [subject, ...rest] = fill(template ?? "", deal).split("\n");
    setDraft({ to: firstContact, cc, subject: template ? subject : "", body: template ? rest.join("\n").replace(/^\n+/, "") : "" });
  };

  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center gap-2">
        <p className="flex-1 text-sm text-fg-muted">
          {cc ? (
            <>
              CC <span className="font-medium text-fg">{cc}</span> on any thread and it lands here.
            </>
          ) : (
            "Threads from teammates' connected inboxes that involve this deal."
          )}
        </p>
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
            <Thread key={thread.thread_id} thread={thread} now={now} onReply={(message) => reply(message, thread)} />
          ))}
        </ul>
      ) : (
        <EmptyState title="No email threads yet" description="Threads show up once someone with a connected Gmail emails a stakeholder or CCs the deal's address." />
      )}
      {draft ? (
        <EmailComposer
          draft={draft}
          dealId={deal.id}
          canSend={canSend}
          onClose={() => setDraft(null)}
          onSent={() => {
            setDraft(null);
            void queryClient.invalidateQueries({ queryKey: getListDealEmailsQueryKey(deal.id) });
          }}
        />
      ) : null}
    </div>
  );
}
