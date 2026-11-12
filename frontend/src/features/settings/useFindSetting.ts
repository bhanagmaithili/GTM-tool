import { useEffect } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";

import { toast } from "@/shared/ui";

const WAIT_MS = 4000;
const GLOW_MS = 2600;

/**
 * Arriving with ?find=<anchor> (from a search): wait for the section to draw (it loads its data first), scroll to that
 * setting, pulse it, and take ?find out of the address. If it never shows, say so and leave the section open.
 */
export function useFindSetting(section: string) {
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const find = params.get("find");
  const inside = params.get("in");

  useEffect(() => {
    if (!find) return;
    const own = `[data-setting="${CSS.escape(find)}"]`;
    // Two settings can share a name; the card they sit in tells them apart.
    const selector = inside ? `[data-setting="${CSS.escape(inside)}"] ${own}` : own;
    let done = false;
    const settle = () => navigate(`/settings/${section}`, { replace: true });
    const show = (element: Element) => {
      done = true;
      observer.disconnect();
      window.clearTimeout(giveUp);
      const reduced = window.matchMedia?.(
        "(prefers-reduced-motion: reduce)",
      ).matches;
      element.scrollIntoView({
        block: "center",
        behavior: reduced ? "auto" : "smooth",
      });
      element.classList.add("setting-found");
      // Not cleared with the effect: taking ?find out of the address re-runs it, and the glow must still end.
      window.setTimeout(
        () => element.classList.remove("setting-found"),
        GLOW_MS,
      );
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
  }, [find, inside, section, navigate]);
}
