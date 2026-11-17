import type { ContentPieceDetail } from "@/shared/api/generated/model";

/** Only a web address is ever opened from a piece (an older piece may hold anything in its link). */
export const webLink = (link: string | null | undefined): string | null => (link && /^https?:\/\/\S+$/i.test(link.trim()) ? link.trim() : null);

/** A video is approved in two stages: the script, then the final file. This says which one it is in and what the author does next. */
export function StageNote({ piece }: { piece: ContentPieceDetail }) {
  if (piece.kind !== "video") return null;
  const final = (piece.stage ?? 1) >= 2;
  const file = webLink(piece.link);
  return (
    <div className="rounded-md border border-border bg-surface-raised px-3 py-2 text-sm" aria-label="Video approval stage">
      <p className="font-medium">{final ? "Stage 2 of 2: the final file" : "Stage 1 of 2: the script"}</p>
      {final ? (
        file ? (
          <a className="break-all text-brand underline" href={file} target="_blank" rel="noopener noreferrer">
            Open the final file
          </a>
        ) : (
          <p className="text-fg-muted">The script is approved. Add the final file's link (a web address), then send it for review again.</p>
        )
      ) : (
        <p className="text-fg-muted">The script is checked first. The final file is approved as a second stage once the script is approved.</p>
      )}
    </div>
  );
}
