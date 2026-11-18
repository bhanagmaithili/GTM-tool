import { useQueryClient } from "@tanstack/react-query";
import { PauseCircle, Play } from "lucide-react";
import { useState } from "react";

import type { AccountHoldView } from "@/shared/api/generated/model";
import { resumeAccountHold, useListAccountHolds } from "@/shared/api/generated/outreach/outreach";
import { isApiError } from "@/shared/api/http";
import { formatDate } from "@/shared/lib/format";
import { useMe } from "@/shared/session/me";
import { Button, Dialog, Field, Textarea, toast } from "@/shared/ui";

/**
 * An account on hold says so on its own page (19 Nov 2026). Once Annie approved a hold it left the rep's Review & send list, the only place it showed, so nobody
 * could see why the account took no one into a campaign, and nobody could lift it. Everyone who opens the account reads the banner; only an admin resumes from here
 * (the rep who placed it still resumes on Review & send). Nothing shows for an account that isn't held.
 */
export function AccountHoldBanner({ accountId, accountName }: { accountId: string; accountName: string }) {
  const queryClient = useQueryClient();
  const { data: me } = useMe();
  const holds = useListAccountHolds({ company_id: accountId });
  const [resuming, setResuming] = useState<AccountHoldView | null>(null);
  const [comment, setComment] = useState("");
  const [busy, setBusy] = useState(false);
  if (!holds.data?.length) return null;
  const isAdmin = Boolean(me?.is_admin && !me.view_only);
  const submit = async () => {
    if (!resuming) return;
    setBusy(true);
    try {
      await resumeAccountHold(resuming.id, { comment: comment.trim() });
      toast.success(`${accountName} is off hold`, { description: "Its people can be added to campaigns again." });
      setResuming(null);
      setComment("");
      // The hold is read by this banner, Review & send and every campaign check on its people.
      void queryClient.invalidateQueries({
        predicate: (query) => ["/api/v2/outreach", "/api/v2/accounts", "/api/v2/prospects", "/api/v2/sequences"].some((prefix) => String(query.queryKey[0]).startsWith(prefix)),
      });
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "That didn't resume");
    } finally {
      setBusy(false);
    }
  };
  return (
    <>
      {holds.data.map((hold) => (
        <div key={hold.id} role="status" className="mt-3 flex flex-wrap items-center gap-2 rounded-md bg-tag-amber-bg px-3 py-2 text-xs text-tag-amber-fg" data-tour="account-hold">
          <PauseCircle aria-hidden className="size-4 shrink-0" />
          <span className="min-w-0 flex-1 basis-64 break-words">
            <span className="block font-medium">
              On hold: {hold.reason_label}: {hold.comment}, since {formatDate(hold.created_at)}
              {hold.placed_by ? `, by ${hold.placed_by}` : ""}
            </span>
            <span className="block">
              Nobody here can be added to a campaign{hold.resume_on ? ` until ${formatDate(hold.resume_on)}, or` : ""} until it is resumed.
              {isAdmin ? "" : " The rep who put it on hold resumes it on Review & send, or an admin resumes it here."}
            </span>
          </span>
          {isAdmin ? (
            <Button size="sm" onClick={() => setResuming(hold)}>
              <Play aria-hidden className="size-3.5" /> Resume
            </Button>
          ) : null}
        </div>
      ))}
      {resuming ? (
        <Dialog
          open
          onOpenChange={(open) => !open && !busy && setResuming(null)}
          title={`Take ${accountName} off hold?`}
          description="Its people can be added to campaigns again, and drafts are written for anyone added."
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
    </>
  );
}
