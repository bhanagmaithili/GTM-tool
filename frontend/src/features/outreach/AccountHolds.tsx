import { Play } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";

import type { AccountHoldView } from "@/shared/api/generated/model";
import { resumeAccountHold } from "@/shared/api/generated/outreach/outreach";
import { isApiError } from "@/shared/api/http";
import { formatDate } from "@/shared/lib/format";
import { Button, Dialog, Field, Tag, Textarea, toast } from "@/shared/ui";

/**
 * Accounts this rep holds because no campaign was running there (6 Nov 2026): nothing new starts or is written for them until the resume date, or until the rep resumes.
 * Annie reviews it like any pause, and a send back lifts it.
 */
export function AccountHolds({ holds, onChanged }: { holds: AccountHoldView[]; onChanged: () => void }) {
  const [resuming, setResuming] = useState<AccountHoldView | null>(null);
  const [comment, setComment] = useState("");
  const [busy, setBusy] = useState(false);
  if (!holds.length) return null;
  const submit = async () => {
    if (!resuming) return;
    setBusy(true);
    try {
      await resumeAccountHold(resuming.id, { comment: comment.trim() });
      toast.success(`${resuming.company_name} is off hold`, { description: "You can start campaigns there again." });
      setResuming(null);
      setComment("");
      onChanged();
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "That didn't resume");
    } finally {
      setBusy(false);
    }
  };
  return (
    <section aria-label="Accounts on hold" className="flex flex-col gap-2" data-tour="review-holds">
      <h2 className="flex flex-wrap items-center gap-2 text-sm font-semibold text-fg">
        Accounts on hold <Tag className="tabular-nums">{holds.length}</Tag>
      </h2>
      <ul className="divide-y divide-line-subtle rounded-lg border border-line">
        {holds.map((hold) => (
          <li key={hold.id} className="flex flex-wrap items-center justify-between gap-2 px-3 py-2 text-sm">
            <span className="min-w-0 flex-1 basis-56">
              <Link to={`/accounts/${hold.company_id}`} className="font-medium break-words text-fg hover:underline">
                {hold.company_name}
              </Link>
              <span className="block break-words text-xs text-fg-muted">
                {hold.reason_label}: {hold.comment}
              </span>
              <span className="block text-xs text-fg-muted">Nothing new starts or is written for it{hold.resume_on ? `, until ${formatDate(hold.resume_on)}` : " until you resume"}.</span>
              {hold.review_status === "pending" ? <span className="block text-xs text-fg-muted">Waiting for Annie&apos;s review</span> : null}
            </span>
            <Button size="sm" onClick={() => setResuming(hold)}>
              <Play aria-hidden className="size-3.5" /> Resume
            </Button>
          </li>
        ))}
      </ul>
      {resuming ? (
        <Dialog
          open
          onOpenChange={(open) => !open && !busy && setResuming(null)}
          title={`Take ${resuming.company_name} off hold?`}
          description="You can start campaigns there again, and drafts are written for anyone you add."
          footer={
            <>
              <Button variant="ghost" disabled={busy} onClick={() => setResuming(null)}>
                Cancel
              </Button>
              <Button variant="primary" disabled={busy || !comment.trim()} onClick={() => void submit()}>
                Resume
              </Button>
            </>
          }
        >
          <Field label="Why it's starting again">
            <Textarea rows={2} value={comment} onChange={(event) => setComment(event.target.value)} />
          </Field>
        </Dialog>
      ) : null}
    </section>
  );
}
