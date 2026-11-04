import { Mail, RotateCcw } from "lucide-react";
import { Link } from "react-router-dom";

import type { DealCycleView, EmailProof as Proof } from "@/shared/api/generated/model";
import { formatDate } from "@/shared/lib/format";
import { Button } from "@/shared/ui";

/** The email that did it, opening on the deal's Emails tab. */
export function EmailProofLink({ dealId, proof }: { dealId: string; proof: Proof }) {
  return (
    <Link to={`/deals/${dealId}?tab=emails`} className="text-accent hover:underline">
      {proof.subject ? `“${proof.subject}”` : "the email"}, {formatDate(proof.at)}
    </Link>
  );
}

/** A draft an email from the rep's own mailbox took as done: which email, and Reopen if it wasn't. */
export function ClearedByEmail({ dealId, proof, busy, onReopen }: { dealId: string; proof: Proof; busy: boolean; onReopen: () => void }) {
  return (
    <p className="flex flex-wrap items-center gap-1.5 rounded-md bg-surface-overlay px-3 py-2 text-xs text-fg-muted" data-tour="cycle-cleared-by">
      <Mail aria-hidden className="size-3.5" /> Done by an email from Gmail, <EmailProofLink dealId={dealId} proof={proof} />, so it wasn't sent from here.
      <Button size="xs" className="ml-auto" disabled={busy} onClick={onReopen}>
        <RotateCcw /> Reopen
      </Button>
    </p>
  );
}

/** Commitments an email kept, each with the email. */
export function KeptByEmail({ view }: { view: DealCycleView }) {
  const kept = view.commitments.filter((item) => item.status === "done" && item.done_by);
  if (!kept.length) return null;
  return (
    <ul className="border-t border-line-subtle px-4 py-2 text-xs text-fg-muted">
      {kept.map((item) => (
        <li key={item.id} className="break-words">
          Done: {item.text}, by <EmailProofLink dealId={view.deal_id} proof={item.done_by as Proof} />
        </li>
      ))}
    </ul>
  );
}
