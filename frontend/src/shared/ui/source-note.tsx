import { formatDate, humanize } from "@/shared/lib/format";
import { Tooltip } from "./overlay";

interface Mark {
  source: string;
  at?: string | null;
}

/** "Apollo · 26 Oct": where an enriched or hand-edited value came from, and when. */
export function SourceNote({ mark }: { mark: Mark | undefined }) {
  if (!mark) return null;
  const manual = mark.source === "manual";
  const who = manual ? "Edited by hand" : mark.source === "import" ? "Imported" : `From ${humanize(mark.source)}`;
  const when = mark.at ? formatDate(mark.at) : null;
  const tip = manual ? "Edited by hand, so enrichment won't overwrite it" : `${who}${when ? ` on ${when}` : ""}. Enrichment refreshes it unless someone edits it by hand.`;
  return (
    <Tooltip content={tip}>
      <span className="text-2xs text-fg-subtle">
        {manual ? "Manual" : humanize(mark.source)}
        {when ? ` · ${when}` : ""}
      </span>
    </Tooltip>
  );
}
