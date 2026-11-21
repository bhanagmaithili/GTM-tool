import { useEffect } from "react";

import { toast } from "@/shared/ui";

const HIGHLIGHT = ["ring-2", "ring-brand", "rounded-md"];

/** The nearest ancestor that scrolls (the drawer's body), or null. */
function scrollParent(el: HTMLElement): HTMLElement | null {
  for (let node = el.parentElement; node; node = node.parentElement) {
    const overflow = window.getComputedStyle(node).overflowY;
    if (overflow === "auto" || overflow === "scroll") return node;
  }
  return null;
}

/** Take action from the Sequences page opens a piece on the control to act on (`?focus=research-notes|approve|publish|final-file|edit|send-for-review`): the drawer opens at the TOP (title and status first, never scrolled into the middle), the control is highlighted for a moment and keyboard focus moves into it without scrolling. If the control is not there, the step was already done. */
export function useFocusControl(focus: string | null | undefined): void {
  useEffect(() => {
    if (!focus) return;
    const timer = window.setTimeout(() => {
      const target = document.querySelector<HTMLElement>(`[data-focus="${focus}"]`);
      if (!target) {
        toast.info("This was already done");
        return;
      }
      scrollParent(target)?.scrollTo({ top: 0 });
      target.classList.add(...HIGHLIGHT);
      target.querySelector<HTMLElement>("textarea, input, select, button, a[href]")?.focus({ preventScroll: true });
      window.setTimeout(() => target.classList.remove(...HIGHLIGHT), 2500);
    }, 150);
    return () => window.clearTimeout(timer);
  }, [focus]);
}
