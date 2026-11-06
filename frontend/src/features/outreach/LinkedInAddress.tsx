import { ExternalLink, Search } from "lucide-react";
import { useState } from "react";

import type { DraftCard } from "@/shared/api/generated/model";
import { outreachDraftLinkedinAddress } from "@/shared/api/generated/outreach/outreach";
import { isApiError } from "@/shared/api/http";
import { Button, Input, Tooltip, toast } from "@/shared/ui";

/** What to search for: the person's name, their company and their title, as one line to paste. */
export const searchLine = (card: DraftCard): string => [card.contact.name, card.account?.name, card.contact.title].filter(Boolean).join(" ");

/**
 * A LinkedIn step whose prospect has no LinkedIn address (Rakesh, 6 Nov 2026): Open link waits, Search web copies who to look for and opens Google, and the rep
 * pastes the profile address they find here. It's saved on the prospect, so Open link works from then on, here and in Watchtower.
 */
export function LinkedInAddress({ card, onSaved }: { card: DraftCard; onSaved?: () => void }) {
  const [address, setAddress] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const search = () => {
    // Both in the click itself, or the browser blocks the tab and the clipboard.
    window.open("https://www.google.com/", "_blank", "noopener,noreferrer");
    const line = searchLine(card);
    if (navigator.clipboard) {
      void navigator.clipboard.writeText(line).then(
        () => toast.success("Copied. Paste it into Google", { description: line }),
        () => toast.error("Couldn't copy. Search for them by hand", { description: line }),
      );
    }
  };
  const save = async () => {
    setBusy(true);
    setError(null);
    try {
      await outreachDraftLinkedinAddress(card.id, { linkedin_url: address });
      toast.success("LinkedIn address saved", { description: "Open link works now." });
      setAddress("");
      onSaved?.();
    } catch (failed) {
      setError(isApiError(failed) ? failed.message : "It wasn't saved");
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="flex w-full flex-col gap-1.5" data-tour="draft-linkedin-address">
      <div className="flex flex-wrap items-center gap-1.5">
        <Tooltip content="There's no LinkedIn profile on file for them. Add it below.">
          <span>
            <Button size="sm" disabled>
              Open link <ExternalLink aria-hidden className="size-3" />
            </Button>
          </span>
        </Tooltip>
        <Button size="sm" variant="secondary" onClick={search}>
          <Search aria-hidden className="size-3.5" /> Search web
        </Button>
      </div>
      <form
        className="flex w-full flex-wrap items-center gap-1.5"
        onSubmit={(event) => {
          event.preventDefault();
          if (address.trim()) void save();
        }}
      >
        <Input aria-label="LinkedIn address" className="min-w-0 flex-1 basis-56" placeholder="linkedin.com/in/their-name" inputMode="url" autoComplete="off" value={address} onChange={(event) => setAddress(event.target.value)} />
        <Button type="submit" size="sm" variant="primary" loading={busy} disabled={!address.trim()}>
          Save
        </Button>
      </form>
      {error ? (
        <p role="alert" className="text-xs text-danger">
          {error}
        </p>
      ) : null}
    </div>
  );
}
