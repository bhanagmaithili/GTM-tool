import { AlertTriangle, Sparkles } from "lucide-react";

import type { MessageCheck } from "@/shared/api/generated/model";
import { Button, MessageText } from "@/shared/ui";

interface Props {
  check: MessageCheck | null | undefined;
  /** A rep's own words: the fix is theirs to take. Left out where the words can't change. */
  onTake?: (text: string) => void;
  /** The AI's read, when it's been asked for here. What's kept on a draft is already in the check's flags. */
  tone?: { reading?: boolean; flags?: string[]; note?: string | null } | null;
}

/** What the check on everything that goes out found: what stops it, a fix to take, and what to look at. Nothing here changes a rep's words until they press it. */
export function MessageCheckBox({ check, onTake, tone }: Props) {
  const stops = check?.stops ?? [];
  const fixes = check?.fixes ?? [];
  const flags = [...new Set([...(check?.flags ?? []), ...(tone?.flags ?? [])])];
  if (!stops.length && !flags.length && !fixes.length && !tone?.reading && !tone?.note) return null;
  const offer = check?.fixed_text && onTake ? check.fixed_text : null;
  return (
    <div data-tour="message-check" className="flex flex-col gap-1.5 text-xs">
      {stops.map((stop) => (
        <p key={stop} role="alert" className="flex items-start gap-1.5 rounded-md bg-warning-soft px-3 py-2 break-words text-fg">
          <AlertTriangle aria-hidden className="mt-0.5 size-3.5 shrink-0 text-warning" /> {stop}
        </p>
      ))}
      {offer ? (
        <details open={stops.length > 0} className="rounded-md border border-line px-3 py-2">
          <summary className="cursor-pointer text-fg">
            <Sparkles aria-hidden className="mr-1 inline size-3.5 text-fg-muted" />
            Tidy it: {fixes.join(". ")}.
          </summary>
          <p className="mt-2 max-h-56 overflow-y-auto rounded bg-surface-overlay px-2.5 py-2 whitespace-pre-wrap break-words text-fg"><MessageText text={offer} /></p>
          <Button size="xs" variant="primary" className="mt-2" onClick={() => onTake?.(offer)}>
            Use this
          </Button>
        </details>
      ) : fixes.length && !check?.fixed_text ? (
        <p className="break-words text-fg-muted">Tidied before you read it: {fixes.join(". ")}.</p>
      ) : null}
      {flags.map((flag) => (
        <p key={flag} className="break-words text-warning">
          {flag}
        </p>
      ))}
      {tone?.reading ? <p className="text-fg-muted">Reading the tone…</p> : null}
      {tone?.note ? <p className="break-words text-fg-muted">{tone.note}</p> : null}
    </div>
  );
}
