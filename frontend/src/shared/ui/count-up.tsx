import { useEffect, useState } from "react";

import { cn } from "@/shared/lib/cn";
import { formatNumber } from "@/shared/lib/format";
import { motionAllowed } from "./motion";

const DURATION_MS = 600;

// Intermediate values keep the target's precision, so whole numbers never flicker through decimals.
function roundLike(target: number, value: number): number {
  if (Number.isInteger(target)) return Math.round(value);
  const places = Math.min(2, (String(target).split(".")[1] ?? "").length);
  return Number(value.toFixed(places));
}

interface CountUpProps {
  value: number;
  /** How the number is written; formatNumber by default. */
  format?: (value: number) => string;
  className?: string;
}

/**
 * A headline number that counts up once, briefly, when it first appears. After that, a new value
 * (a refetch, a filter) just shows; with reduced motion it never counts.
 */
export function CountUp({ value, format = formatNumber, className }: CountUpProps) {
  // Decided on mount, so only the first paint ever counts.
  const [counting, setCounting] = useState(() => Number.isFinite(value) && Math.abs(value) >= 2 && motionAllowed());
  const [progress, setProgress] = useState(0);

  useEffect(() => {
    if (!counting) return;
    let frame = 0;
    const began = performance.now();
    const tick = (now: number) => {
      const t = Math.min(1, (now - began) / DURATION_MS);
      setProgress(1 - (1 - t) ** 3);
      if (t < 1) frame = requestAnimationFrame(tick);
      else setCounting(false);
    };
    frame = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frame);
  }, [counting]);

  return <span className={cn("tabular-nums", className)}>{format(counting ? roundLike(value, value * progress) : value)}</span>;
}
