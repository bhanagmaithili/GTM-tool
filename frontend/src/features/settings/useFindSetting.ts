import { useEffect } from "react";
import { useSearchParams } from "react-router-dom";

import { toast } from "@/shared/ui";

const WAIT_MS = 8000;
/** The ring stays until the person clicks, types or scrolls, but never longer than this. */
const RING_MAX_MS = 15_000;
/** Interaction in the first moments (the page scrolling itself, a stray key) does not count. */
const RING_GRACE_MS = 1200;

/** Put a ring on the element until the person acts, then take it off. */
function ring(element: Element) {
  element.classList.add("setting-found");
  const events = ["pointerdown", "keydown", "wheel", "touchstart"] as const;
  let off = false;
  const clear = () => {
    if (off) return;
    off = true;
    element.classList.remove("setting-found");
    for (const name of events) window.removeEventListener(name, onAct, true);
    window.clearTimeout(limit);
  };
  const started = Date.now();
  const onAct = () => {
    if (Date.now() - started > RING_GRACE_MS) clear();
  };
  // Not tied to the effect: taking ?find out of the address re-runs it, and the ring must go on.
  for (const name of events) window.addEventListener(name, onAct, true);
  const limit = window.setTimeout(clear, RING_MAX_MS);
}

/**
 * Arriving with ?find=<anchor> (from a search): wait for the section to draw (it loads its data first), scroll to that
 * setting, ring it, and take ?find and ?in out of the address (other parts of it, like the Fields page's ?field, stay).
 * If it never shows, say so and leave the section open.
 */
export function useFindSetting() {
  const [params, setParams] = useSearchParams();
  const find = params.get("find");
  const inside = params.get("in");

  useEffect(() => {
    if (!find) return;
    const own = `[data-setting="${CSS.escape(find)}"]`;
    // Two settings can share a name; the card they sit in tells them apart.
    const selector = inside ? `[data-setting="${CSS.escape(inside)}"] ${own}` : own;
    let done = false;
    const settle = () =>
      setParams(
        (current) => {
          const next = new URLSearchParams(current);
          next.delete("find");
          next.delete("in");
          return next;
        },
        { replace: true },
      );
    const show = (element: Element) => {
      done = true;
      observer.disconnect();
      window.clearTimeout(giveUp);
      const reduced = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
      element.scrollIntoView({ block: "center", behavior: reduced ? "auto" : "smooth" });
      ring(element);
      settle();
    };
    const look = () => {
      const element = document.querySelector(selector);
      if (element && !done) show(element);
    };
    const observer = new MutationObserver(look);
    observer.observe(document.body, { childList: true, subtree: true });
    const giveUp = window.setTimeout(() => {
      if (done) return;
      done = true;
      observer.disconnect();
      toast.info("Opened the section, but couldn't find that exact setting.");
      settle();
    }, WAIT_MS);
    look();
    return () => {
      observer.disconnect();
      window.clearTimeout(giveUp);
    };
  }, [find, inside, setParams]);
}
