import { ExternalLink } from "lucide-react";
import { useState } from "react";

import { safeLinkedIn } from "@/features/prospects/links";
import type { AddressFinding } from "@/shared/api/generated/model";
import { outreachDraftFindLinkedinAnswer, outreachDraftLinkedinAddress } from "@/shared/api/generated/outreach/outreach";
import { isApiError } from "@/shared/api/http";
import { useAuth } from "@/shared/session/auth";
import { Button, toast } from "@/shared/ui";

interface Props {
  draftId: string;
  finding: AddressFinding;
  /** The rep said Yes and the address is saved on the prospect: the card should be read again. */
  onSaved?: () => void;
  /** The rep said No: nothing is saved, and the finder won't offer that page for them again. */
  onRefused: () => void;
}

/**
 * The profile Find their LinkedIn turned up (Rakesh, 14 Nov 2026): who it searched for, a link to the page to check in a new tab, and Accept or Reject. Accept saves it on the prospect
 * the same way a pasted address is saved. Reject is remembered for that person and page. An admin viewing as the rep can find and check the page, but the answer stays the rep's.
 */
export function AddressSuggestion({ draftId, finding, onSaved, onRefused }: Props) {
  const [busy, setBusy] = useState<"yes" | "no" | null>(null);
  const [error, setError] = useState<string | null>(null);
  const { isImpersonating, user } = useAuth();
  const page = safeLinkedIn(finding.url ?? null);
  const known = finding.via === "crm";
  if (!page || (!known && !finding.suggestion_id)) return null;
  const answer = async (choice: "yes" | "no") => {
    setBusy(choice);
    setError(null);
    try {
      // Another record of them holds it: nothing is stored for a No (it is only hidden here), a Yes saves it like a pasted address, and never over one they already have.
      if (known) {
        if (choice === "yes") await outreachDraftLinkedinAddress(draftId, { linkedin_url: page });
      } else await outreachDraftFindLinkedinAnswer(draftId, finding.suggestion_id as string, { answer: choice });
      if (choice === "yes") {
        toast.success("LinkedIn address saved", { description: "Open link works now." });
        onSaved?.();
      } else {
        onRefused();
      }
    } catch (failed) {
      setError(isApiError(failed) ? failed.message : "That wasn't saved");
    } finally {
      setBusy(null);
    }
  };
  return (
    <div className="flex w-full flex-col gap-1.5 rounded-md border border-line bg-surface p-2 text-sm" data-testid="address-suggestion">
      <p>
        {known ? <>Another record of </> : <>Is this </>}
        <span className="font-medium">{finding.name}</span> at <span className="font-medium">{finding.company}</span>
        {known ? " has this address. Use it here?" : "?"}
      </p>
      <a className="inline-flex w-fit items-center gap-1 break-all text-accent underline-offset-2 hover:underline" href={page} target="_blank" rel="noopener noreferrer">
        {page.replace(/^https?:\/\/(www\.)?/, "")} <ExternalLink aria-hidden className="size-3 shrink-0" />
      </a>
      {isImpersonating ? (
        <p className="text-xs text-fg-muted">Accept or reject is for {user?.name?.split(" ")[0] || "the rep"}.</p>
      ) : (
        <div className="flex items-center gap-1.5">
          <Button size="sm" variant="primary" loading={busy === "yes"} disabled={busy !== null} onClick={() => void answer("yes")}>
            {known ? "Use it" : "Accept"}
          </Button>
          <Button size="sm" variant="secondary" loading={busy === "no"} disabled={busy !== null} onClick={() => void answer("no")}>
            {known ? "Not them" : "Reject"}
          </Button>
        </div>
      )}
      {error ? (
        <p role="alert" className="text-xs text-danger">
          {error}
        </p>
      ) : null}
    </div>
  );
}
