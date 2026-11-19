import { ExternalLink, Search, UserSearch } from "lucide-react";
import { useState } from "react";

import type { AddressFinding, DraftCard } from "@/shared/api/generated/model";
import { outreachDraftFindLinkedin, outreachDraftFindLinkedinNotFound, outreachDraftLinkedinAddress } from "@/shared/api/generated/outreach/outreach";
import { isApiError } from "@/shared/api/http";
import { Button, Input, Tooltip, toast } from "@/shared/ui";
import { AddressSuggestion } from "./AddressSuggestion";
import { keptFinding } from "./cardFacts";

/** What to search for: the person's name, their company and their title, as one line to paste. */
export const searchLine = (card: DraftCard): string => [card.contact.name, card.account?.name, card.contact.title].filter(Boolean).join(" ");

/**
 * A LinkedIn step whose prospect has no LinkedIn address (Rakesh, 6 Nov 2026): Open link waits, Search web opens the Google results for who to look for (and copies the same line), and the rep
 * pastes the profile address they find here. Find their LinkedIn (14 Nov 2026) searches for it when pressed, and the rep says Yes or No to the page it finds. It's saved on the prospect, so Open link works from then on, here and in Watchtower.
 */
export function LinkedInAddress({ card, onSaved }: { card: DraftCard; onSaved?: () => void }) {
  const [address, setAddress] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [finding, setFinding] = useState<AddressFinding | null>(() => keptFinding(card));
  const [searching, setSearching] = useState(false);
  const [refused, setRefused] = useState(false);
  const [notFound, setNotFound] = useState(Boolean(card.address_hint?.not_found));
  const couldNot = async () => {
    try {
      await outreachDraftFindLinkedinNotFound(card.id);
      setNotFound(true);
      setRefused(false);
      onSaved?.();
    } catch (failed) {
      setError(isApiError(failed) ? failed.message : "That wasn't saved");
    }
  };
  const find = async () => {
    setSearching(true);
    setError(null);
    try {
      const found = await outreachDraftFindLinkedin(card.id);
      setFinding(found);
      if (found.state === "nofind") setNotFound(true);
      if (found.state === "has_address") onSaved?.();
    } catch (failed) {
      setError(isApiError(failed) ? failed.message : "The search didn't run. Paste the address instead.");
    } finally {
      setSearching(false);
    }
  };
  const search = () => {
    // Both in the click itself, or the browser blocks the tab and the clipboard.
    const line = searchLine(card);
    window.open(`https://www.google.com/search?q=${encodeURIComponent(line)}`, "_blank", "noopener,noreferrer");
    if (navigator.clipboard) {
      void navigator.clipboard.writeText(line).then(
        () => toast.success("Searching Google. Also copied", { description: line }),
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
        {notFound ? null : (
          <Button size="sm" variant="primary" loading={searching} onClick={() => void find()}>
            <UserSearch aria-hidden className="size-3.5" /> Find their LinkedIn
          </Button>
        )}
        <Button size="xs" variant="ghost" onClick={search}>
          <Search aria-hidden className="size-3" /> Search web
        </Button>
      </div>
      {finding?.state === "found" ? <AddressSuggestion draftId={card.id} finding={finding} onSaved={onSaved} onRefused={() => { setFinding({ ...finding, state: "none", url: null, suggestion_id: null, message: null }); setRefused(true); }} /> : null}
      {refused ? (
        <p className="flex flex-wrap items-center gap-1.5 text-xs text-fg-muted">
          Okay, not them. Type the right address below, or
          <Button size="xs" variant="ghost" onClick={() => void couldNot()}>Could not find them</Button>
        </p>
      ) : null}
      {notFound ? <p className="text-xs text-fg-muted">You said they can't be found. Paste their address if you get it.</p> : null}
      {finding && finding.state !== "found" && finding.message && !refused ? <p className="text-xs text-fg-muted">{finding.message}</p> : null}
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
