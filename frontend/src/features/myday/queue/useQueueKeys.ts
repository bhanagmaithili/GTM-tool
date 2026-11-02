import { useEffect, useRef } from "react";

const TYPING = "input, textarea, select, [contenteditable='true']";

export interface QueueKeys {
  /** The rows in order, as they show. */
  ids: string[];
  /** What looks selected: a highlighted row or Up next. With nothing selected, the row keys do nothing. */
  focusId: string | null;
  onFocus: (id: string) => void;
  /** 1 to 4 pick the tab. */
  onTab: (index: number) => void;
  onHelp: () => void;
  /** The focused row's: call, email, done, snooze. Each does nothing where it doesn't apply. */
  onCall: (id: string) => void;
  onEmail: (id: string) => void;
  onDone: (id: string) => void;
  onSnooze: (id: string) => void;
}

/** j/k move, Enter does the row's main thing, single keys for the rest. Off while typing, or with a window or menu open. */
export function useQueueKeys(keys: QueueKeys, enabled: boolean) {
  const latest = useRef(keys);
  latest.current = keys;
  useEffect(() => {
    if (!enabled) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.metaKey || event.ctrlKey || event.altKey) return;
      const target = event.target as HTMLElement | null;
      if (target?.closest?.(TYPING) || document.querySelector("[role='dialog'], [role='menu']")) return;
      const now = latest.current;
      const key = event.key.toLowerCase();
      if (key === "?") {
        event.preventDefault();
        now.onHelp();
        return;
      }
      if (["1", "2", "3", "4"].includes(key)) {
        event.preventDefault();
        now.onTab(Number(key) - 1);
        return;
      }
      if (key === "j" || key === "k") {
        if (!now.ids.length) return;
        const at = now.focusId ? now.ids.indexOf(now.focusId) : -1;
        const next = key === "j" ? Math.min(at + 1, now.ids.length - 1) : Math.max(at - 1, 0);
        event.preventDefault();
        now.onFocus(now.ids[next]);
        return;
      }
      const at = now.focusId;
      if (!at) return;
      if (key === "enter") {
        // Enter on a button or link is that control's own click.
        if (target?.closest?.("button, a")) return;
        const row = document.querySelector(`[data-queue-id="${CSS.escape(at)}"], [data-queue-id="now:${CSS.escape(at)}"]`);
        const action = row?.querySelector<HTMLElement>("[data-row-primary] a, [data-row-primary] button");
        if (action) {
          event.preventDefault();
          action.click();
        }
      } else if (key === "c") now.onCall(at);
      else if (key === "e") now.onEmail(at);
      else if (key === "d") now.onDone(at);
      else if (key === "s") now.onSnooze(at);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [enabled]);
}
