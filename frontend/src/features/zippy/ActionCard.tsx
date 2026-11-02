import { useQueryClient } from "@tanstack/react-query";
import { Check, CheckSquare, ExternalLink, FileText, Handshake, Mail, NotebookPen, UserRound, X } from "lucide-react";
import { useState } from "react";

import { MessageCheckBox } from "@/features/reach/MessageCheckBox";
import { SendingFrom } from "@/features/reach/SendingFrom";
import { useOwnMailbox } from "@/features/reach/useOwnMailbox";
import { useToneGate } from "@/features/reach/useToneGate";
import type { Card } from "@/shared/api/generated/model";
import { decideZippyAction } from "@/shared/api/generated/assistant/assistant";
import { isApiError } from "@/shared/api/http";
import { cn } from "@/shared/lib/cn";
import { Button, Input, Tag, Textarea, toast } from "@/shared/ui";
import { applyCard, touched } from "./apply";

const ICONS: Record<string, typeof Check> = { task: CheckSquare, deal: Handshake, note: NotebookPen, email: Mail, prospect: UserRound, meeting: FileText, document: FileText };
const VERB: Record<string, string> = { email: "Send", task: "Create task", note: "Add note", document: "Create in Drive" };

/**
 * A change Zippy proposes: nothing happens until Apply, which runs the page's own write. While the answer is still
 * `writing`, the card isn't saved, so applying it then would run the write with nowhere to record it, and the stored
 * card would offer Apply again.
 */
export function ActionCard({ card, onDecided, writing = false }: { card: Card; onDecided: () => void; writing?: boolean }) {
  const queryClient = useQueryClient();
  const [status, setStatus] = useState(card.status);
  const [result, setResult] = useState<Record<string, unknown> | null>(card.result ?? null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const email = card.kind === "email";
  const [draft, setDraft] = useState({ to: String(card.payload.to ?? ""), subject: String(card.payload.subject ?? ""), body: String(card.payload.body ?? "") });
  const Icon = ICONS[card.kind] ?? Check;
  const done = status !== "pending" && status !== "failed";
  const mailbox = useOwnMailbox(email);
  const tone = useToneGate("email", null);

  const decide = async (next: "applied" | "dismissed" | "failed", message?: string, produced?: Record<string, unknown>) => {
    setStatus(next);
    await decideZippyAction(card.id, { status: next, error: message ?? null, result: produced ?? null }).catch(() => undefined);
    onDecided();
  };
  const apply = async () => {
    setBusy(true);
    setError(null);
    try {
      const read = email ? await tone.pass(draft.body) : null;
      if (read && !read.go) return;
      const produced = await applyCard(card, email ? draft : undefined);
      if (produced) setResult(produced);
      await decide("applied", undefined, produced);
      await Promise.all(touched(card).map((prefix) => queryClient.invalidateQueries({ predicate: (q) => String(q.queryKey[0]).startsWith(prefix) })));
      toast.success(email ? `Email sent from your Gmail${read?.didntRun ? ". The tone read didn't run" : ""}` : card.kind === "document" ? "Document created in your Drive" : "Done");
    } catch (failure) {
      const message = isApiError(failure) ? failure.message : failure instanceof Error ? failure.message : "That didn't work";
      setError(message);
      await decide("failed", message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className={cn("rounded-lg border bg-surface text-sm", done ? "border-line-subtle" : "border-line shadow-card")}>
      <div className="flex items-start gap-2 px-3 pt-2.5">
        <span className="mt-0.5 grid size-5 shrink-0 place-items-center rounded-[4px] bg-brand-soft text-brand-strong">
          <Icon aria-hidden className="size-3.5" />
        </span>
        <p className="min-w-0 flex-1 font-medium text-fg">{card.title}</p>
        {status === "applied" ? <Tag color="green">Applied</Tag> : status === "dismissed" ? <Tag>Dismissed</Tag> : null}
      </div>
      {email && !done && mailbox.from ? <SendingFrom from={mailbox.from} className="px-3 pt-1" /> : null}
      {email && !done ? (
        <div className="flex flex-col gap-1.5 px-3 pt-2">
          <Input aria-label="To" value={draft.to} onChange={(event) => setDraft({ ...draft, to: event.target.value })} className="h-7 text-xs" />
          <Input aria-label="Subject" value={draft.subject} onChange={(event) => setDraft({ ...draft, subject: event.target.value })} className="h-7 text-xs" />
          <Textarea
            aria-label="Email"
            value={draft.body}
            rows={Math.min(12, draft.body.split("\n").length + 1)}
            onChange={(event) => setDraft({ ...draft, body: event.target.value })}
            className="text-xs"
          />
        </div>
      ) : (
        <ul className={cn("flex flex-col gap-0.5 px-3 pt-1.5 text-xs", done ? "text-fg-subtle" : "text-fg-muted")}>
          {card.lines.map((line) => (
            <li key={line} className="break-words">
              {line}
            </li>
          ))}
          {email && done ? <li className="whitespace-pre-line text-fg-subtle">{draft.body.slice(0, 280)}</li> : null}
        </ul>
      )}
      {email && !done ? (
        <div className="px-3 pt-1.5">
          <MessageCheckBox check={null} tone={{ reading: tone.reading, flags: tone.shown(draft.body)?.flags, note: tone.shown(draft.body)?.note }} />
        </div>
      ) : null}
      {error ? <p className="px-3 pt-1.5 text-xs text-danger">{error}</p> : null}
      {typeof result?.drive_url === "string" || typeof result?.url === "string" ? (
        <a
          href={typeof result.drive_url === "string" ? result.drive_url : `${import.meta.env.VITE_API_URL ?? ""}${String(result.url)}`}
          target="_blank"
          rel="noreferrer noopener"
          className="mx-3 mt-2 inline-flex items-center gap-1.5 self-start text-xs font-medium text-brand-strong hover:underline"
        >
          <ExternalLink className="size-3.5" /> {`Open ${String(result.name ?? "the document")}`}
        </a>
      ) : null}
      <div className="flex items-center gap-1.5 px-3 pt-2 pb-2.5">
        {done ? null : (
          <>
            <Button size="xs" variant="primary" disabled={busy || writing} onClick={() => void apply()}>
              <Check /> {tone.reading ? "Reading the tone…" : busy ? "Working…" : status === "failed" ? "Try again" : email && tone.anyway(draft.body) ? "Send anyway" : (VERB[card.kind] ?? "Apply")}
            </Button>
            <Button size="xs" variant="ghost" disabled={busy || writing} onClick={() => void decide("dismissed")}>
              <X /> Dismiss
            </Button>
            {writing ? (
              <span className="ml-auto text-[11px] text-fg-subtle">Ready once Zippy finishes</span>
            ) : email ? (
              <span className="ml-auto text-[11px] text-fg-subtle">Logged on the record</span>
            ) : null}
          </>
        )}
      </div>
    </div>
  );
}
