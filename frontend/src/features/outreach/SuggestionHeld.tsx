import type { SuggestionHeldLine } from "@/features/settings/watchtower/catchUp";

/** "What they wrote" on an Is this them? card: what the other person wrote in that LinkedIn conversation, so the rep can tell who it is. Held for this rep only; nothing else sees it. */
export function SuggestionHeld({ lines }: { lines: SuggestionHeldLine[] }) {
  if (!lines.length) return null;
  return (
    <section className="flex flex-col gap-1 rounded-md bg-surface-overlay px-3 py-2" aria-label="What they wrote">
      <p className="text-xs font-semibold tracking-wide text-fg-muted uppercase">What they wrote</p>
      <ul className="flex flex-col gap-1">
        {lines.map((line, index) => (
          <li key={`${index}-${line.label}`} className="text-sm break-words whitespace-pre-wrap text-fg">
            <span className="text-xs text-fg-muted">{line.label}: </span>
            {line.text}
          </li>
        ))}
      </ul>
      <p className="text-xs text-fg-muted">What they wrote is kept here for up to 14 days until you answer; Yes saves it to their timeline, No deletes it.</p>
    </section>
  );
}
