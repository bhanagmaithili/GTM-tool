import type { ContentPieceDetail } from "@/shared/api/generated/model";

const SAFE = /^https?:\/\//i;

/** A page's staging preview, as a link that opens in a new tab. Only http and https addresses are ever made into a link. */
export function StagingLink({ piece }: { piece: Pick<ContentPieceDetail, "staging_link"> }) {
  const link = piece.staging_link?.trim();
  if (!link || !SAFE.test(link)) return null;
  return (
    <p className="text-sm">
      <a className="break-all text-brand underline" href={link} target="_blank" rel="noopener noreferrer">
        Framer staging preview
      </a>
    </p>
  );
}
