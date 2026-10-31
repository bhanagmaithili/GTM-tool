import { useEffect, useState } from "react";

import { tourElement } from "./playback";

const GIVE_UP_AFTER = 2500;

/** Where a step's element is, kept up to date as the page moves. `missing` means it never turned up, so the card doesn't strand anyone. */
export function useTourTarget(name: string | undefined, stepKey: string | null): { rect: DOMRect | null; missing: boolean } {
  const [rect, setRect] = useState<DOMRect | null>(null);
  const [missing, setMissing] = useState(false);
  useEffect(() => {
    setRect(null);
    setMissing(false);
    if (!name) return;
    let scrolled = false;
    const started = Date.now();
    const look = () => {
      const element = tourElement(name);
      const found = element?.getBoundingClientRect();
      if (element && found && found.width > 0 && found.height > 0) {
        if (!scrolled) {
          scrolled = true;
          element.scrollIntoView({ block: "center", inline: "nearest" });
          return;
        }
        setMissing(false);
        setRect((current) => (current && current.top === found.top && current.left === found.left && current.width === found.width && current.height === found.height ? current : found));
      } else if (Date.now() - started > GIVE_UP_AFTER) {
        setRect(null);
        setMissing(true);
      }
    };
    look();
    const timer = window.setInterval(look, 120);
    return () => window.clearInterval(timer);
  }, [name, stepKey]);
  return { rect, missing };
}
