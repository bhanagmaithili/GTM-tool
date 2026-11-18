import { useGetContentLinkedinProfiles } from "@/shared/api/generated/content/content";
import type { ContentPieceDetail } from "@/shared/api/generated/model";
import { Button, toast } from "@/shared/ui";
import { copyText } from "./copyText";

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
  const own = profiles.data?.people.find((p) => p.user_id === piece.byline?.id)?.url;
  const address = own ?? profiles.data?.company ?? null;
  const go = async () => {
    const copied = await copyText(piece.body);
    window.open(address ?? LINKEDIN, "_blank", "noopener,noreferrer");
    if (copied) toast.success("Post copied. Paste it on LinkedIn.");
    else toast.error("Couldn't copy the post. Select the text and copy it by hand.");
  };
  return (
    <section aria-label="Post on LinkedIn" className="flex flex-col gap-2 rounded-lg border border-line p-3">
      <p className="text-sm text-fg-muted">
        Ready to post{piece.byline ? ` as ${piece.byline.name}` : ""}. The button copies the text and opens {own ? "their profile" : address ? "the company page" : "LinkedIn"}. Upload the images there yourself, then press Mark as posted below.
        {address ? "" : " No LinkedIn address is saved for this yet: an admin can add it in Publish slots."}
      </p>
      <div>
        <Button variant="primary" onClick={() => void go()}>
          Copy post and open LinkedIn
        </Button>
      </div>
    </section>
  );
}
