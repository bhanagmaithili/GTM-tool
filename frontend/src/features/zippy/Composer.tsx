import { ArrowUp, Square, X } from "lucide-react";
import { useState } from "react";

import type { PageContext } from "@/shared/api/generated/model";
import { cn } from "@/shared/lib/cn";
import { Tooltip } from "@/shared/ui";

interface Props {
  busy: boolean;
  disabled: boolean;
  page: PageContext | null;
  onSend: (text: string, withPage: boolean) => void;
  onStop: () => void;
}

/** Ask Zippy: Enter sends, Shift+Enter adds a line. The record on screen goes along unless you take it off. */
export function Composer({ busy, disabled, page, onSend, onStop }: Props) {
  const [text, setText] = useState("");
  const [withPage, setWithPage] = useState(true);
  const send = () => {
    if (!text.trim() || busy || disabled) return;
    onSend(text.trim(), withPage);
    setText("");
  };
  return (
    <div className="border-t border-line bg-surface px-3 pt-2 pb-3">
      {page && withPage ? (
        <span className="mb-1.5 inline-flex max-w-full items-center gap-1 rounded-[5px] bg-brand-soft py-0.5 pr-1 pl-1.5 text-[11px] text-fg">
          <span className="truncate">{`On ${page.label ?? `this ${page.type}`}`}</span>
          <Tooltip content="Ask without this record">
            <button type="button" aria-label="Ask without this record" onClick={() => setWithPage(false)} className="rounded text-fg-muted hover:text-fg">
              <X className="size-3" />
            </button>
          </Tooltip>
        </span>
      ) : null}
      <div
        className={cn("flex items-end gap-2 rounded-xl border bg-surface px-3 py-2 transition-colors focus-within:border-brand", disabled ? "border-line-subtle" : "border-line")}
      >
        <textarea
          aria-label="Ask Zippy"
          rows={1}
          value={text}
          disabled={disabled}
          placeholder={disabled ? "Zippy can't answer right now" : "Ask about a deal, your day, the pipeline…"}
          onChange={(event) => setText(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
              event.preventDefault();
              send();
            }
          }}
          className="field-sizing-content max-h-40 min-h-6 min-w-0 flex-1 resize-none bg-transparent text-sm text-fg outline-none placeholder:text-fg-subtle"
        />
        {busy ? (
          <Tooltip content="Stop">
            <button type="button" aria-label="Stop" onClick={onStop} className="grid size-7 shrink-0 place-items-center rounded-lg bg-ink text-ink-fg hover:bg-ink-hover">
              <Square className="size-3 fill-current" />
            </button>
          </Tooltip>
        ) : (
          <button
            type="button"
            aria-label="Send"
            disabled={!text.trim() || disabled}
            onClick={send}
            className="grid size-7 shrink-0 place-items-center rounded-lg bg-ink text-ink-fg transition-colors hover:bg-ink-hover disabled:bg-surface-overlay disabled:text-fg-subtle"
          >
            <ArrowUp className="size-4" />
          </button>
        )}
      </div>
    </div>
  );
}
