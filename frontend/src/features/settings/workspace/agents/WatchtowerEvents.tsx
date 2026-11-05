import type { DiagLine } from "@/shared/api/generated/model";
import { formatRelative } from "@/shared/lib/format";

/** A rep's last Watchtower events, for explaining a pause: the page type and a result word, never message or post content (Rakesh, 5 Nov). */
export function WatchtowerEvents({ name, lines }: { name: string; lines: DiagLine[] | undefined }) {
  if (!lines?.length) return null;
  return (
    <details className="mt-1 text-xs text-fg-muted">
      <summary className="cursor-pointer">What Watchtower saw ({lines.length})</summary>
      <ul aria-label={`Watchtower events for ${name}`} className="mt-1 flex max-w-72 flex-col gap-0.5">
        {lines.map((line) => (
          <li key={`${line.at}-${line.kind}-${line.page ?? ""}`} className="break-words">
            <span className="tabular-nums">{formatRelative(line.at)}</span> · {line.kind.replace(/[_-]/g, " ")}
            {line.page ? ` on ${line.page.replace(/[_-]/g, " ")}` : ""}
            {line.result ? `: ${line.result.replace(/[_-]/g, " ")}` : ""}
            {line.detail ? ` (${line.detail})` : ""}
          </li>
        ))}
      </ul>
    </details>
  );
}
