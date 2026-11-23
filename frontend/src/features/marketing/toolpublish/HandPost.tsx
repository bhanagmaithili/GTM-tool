import { useGetContentLinkedinProfiles, useListPieceFiles } from "@/shared/api/generated/content/content";
import type { ContentPieceDetail } from "@/shared/api/generated/model";
import { Button, toast } from "@/shared/ui";
import { copyText, imagesAsWords } from "./copyText";

const LINKEDIN = "https://www.linkedin.com/";
const HAND_KINDS: ReadonlySet<string> = new Set(["post", "founder_post"]);

/**
 * An approved LinkedIn post, posted by a person. One button copies the text and opens the right profile (the person the post is for, else the company page) in a new tab.
 * The CRM posts nothing and calls LinkedIn never. Images are added by the person on LinkedIn; Mark as posted stays where it is.
 */
export function HandPost({ piece }: { piece: ContentPieceDetail }) {
  if (piece.status !== "approved" || !HAND_KINDS.has(piece.kind) || !/linkedin/i.test(piece.channel ?? "")) return null;
  return <Ready piece={piece} />;
}

function Ready({ piece }: { piece: ContentPieceDetail }) {
  const profiles = useGetContentLinkedinProfiles();
  const files = useListPieceFiles(piece.id, { query: { staleTime: 10_000 } }).data?.files ?? [];
  const own = profiles.data?.people.find((p) => p.user_id === piece.byline?.id)?.url;
  const company = profiles.data?.company ?? null;
  const address = own ?? company;
  const who = piece.byline?.name ?? null;
  // Honest about where it goes: a person's own profile only when one is saved for them.
  const opens = own ? `${who ?? "their"}${who ? "'s" : ""} profile` : company ? "the company page" : "LinkedIn";
  const note = own ? "" : who ? (company ? `No LinkedIn address is saved for ${who}, so it opens the company page. An admin can add theirs in Publish slots.` : `No LinkedIn address is saved for ${who} or the company. An admin can add them in Publish slots.`) : company ? "" : "No LinkedIn address is saved yet: an admin can add them in Publish slots.";
  const go = async () => {
    const copied = await copyText(imagesAsWords(piece.body, files, true));
    window.open(address ?? LINKEDIN, "_blank", "noopener,noreferrer");
    if (copied) toast.success("Post copied. Paste it on LinkedIn.");
    else toast.error("Couldn't copy the post. Select the text and copy it by hand.");
  };
  return (
    <section aria-label="Post on LinkedIn" className="flex flex-col gap-2 rounded-lg border border-line p-3">
      <p className="text-sm text-fg-muted">
        Ready to post{who ? ` as ${who}` : ""}. The button copies the text and opens {opens}. Upload the images there yourself, then press Mark as posted below.
        {note ? ` ${note}` : ""}
      </p>
      <div>
        <Button variant="primary" onClick={() => void go()}>
          Copy post and open LinkedIn
        </Button>
      </div>
    </section>
  );
}
