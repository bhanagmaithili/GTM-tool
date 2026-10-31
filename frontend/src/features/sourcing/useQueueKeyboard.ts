import { useEffect, useRef, useState } from "react";

import type { ReviewAction } from "./QueueRowActions";

const TYPING = "input, textarea, select, [contenteditable='true']";
const ACTIONS: Record<string, ReviewAction> = { a: "approve", i: "ignore", c: "comment" };

interface Options {
  ids: string[];
  openId: string | null;
  onToggle: (id: string) => void;
  onAction: (action: ReviewAction, id: string) => void;
  reviewable: (id: string) => boolean;
}

/** J and K move down the queue, Enter opens the row, A approves, I ignores, C comments. Never while typing or in a dialog. */
export function useQueueKeyboard({ ids, openId, onToggle, onAction, reviewable }: Options) {
  const [cursor, setCursor] = useState<string | null>(null);
  const latest = useRef({ ids, openId, onToggle, onAction, reviewable, cursor });
  latest.current = { ids, openId, onToggle, onAction, reviewable, cursor };

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.metaKey || event.ctrlKey || event.altKey) return;
      const target = event.target as HTMLElement | null;
      if (target?.closest?.(TYPING) || document.querySelector("[role='dialog'], [role='menu']")) return;
      const now = latest.current;
      const at = now.cursor ?? now.openId;
      const key = event.key.toLowerCase();
      if (key === "j" || key === "k") {
        if (!now.ids.length) return;
        const index = at ? now.ids.indexOf(at) : -1;
        const next = key === "j" ? Math.min(index + 1, now.ids.length - 1) : Math.max(index - 1, 0);
        event.preventDefault();
        setCursor(now.ids[next]);
        return;
      }
      if (!at || !now.ids.includes(at)) return;
      if (key === "enter") {
        // Enter on a button or link is that control's own click.
        if (target?.closest?.("button, a")) return;
        event.preventDefault();
        now.onToggle(at);
        return;
      }
      const action = ACTIONS[key];
      if (action && now.reviewable(at)) {
        event.preventDefault();
        now.onAction(action, at);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  return { cursor, setCursor };
}
