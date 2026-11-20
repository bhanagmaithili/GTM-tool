import { useEffect } from "react";

import { toast } from "@/shared/ui";

const HIGHLIGHT = ["ring-2", "ring-brand", "rounded-md"];

/** Take action from the Sequences page opens a piece on the control to act on (`?focus=research-notes|approve|publish|final-file|edit|send-for-review`): the control is scrolled into view, highlighted for a moment and keyboard focus moves into it. If the control is not there, the step was already done. */
export function useFocusControl(focus: string | null | undefined): void {
  useEffect(() => {
    if (!focus) return;
    const timer = window.setTimeout(() => {
      const target = document.querySelector<HTMLElement>(`[data-focus="${focus}"]`);
      if (!target) {
        toast.info("This was already done");
        return;
      }
      target.scrollIntoView({ block: "center", behavior: "smooth" });
      target.classList.add(...HIGHLIGHT);
      target.querySelector<HTMLElement>("textarea, input, select, button, a[href]")?.focus({ preventScroll: true });
      window.setTimeout(() => target.classList.remove(...HIGHLIGHT), 2500);
    }, 150);
    return () => window.clearTimeout(timer);
  }, [focus]);
}
