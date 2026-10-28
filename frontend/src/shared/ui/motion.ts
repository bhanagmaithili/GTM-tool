import { useEffect, useState, type RefObject } from "react";

/*
 * The JavaScript side of the motion system (the CSS side is motion.css). It reads the same tokens,
 * so reduced motion, set by the system or previewed in the UI kit gallery, stops both at once.
 */

function rootStyle(): CSSStyleDeclaration | null {
  if (typeof window === "undefined" || typeof window.getComputedStyle !== "function") return null;
  return window.getComputedStyle(document.documentElement);
}

/** False when the reader asks for reduced motion, and wherever the stylesheet isn't loaded (tests). */
export function motionAllowed(): boolean {
  const value = rootStyle()?.getPropertyValue("--ui-motion").trim();
  return Boolean(value) && value !== "0";
}

function durationToken(name: string, fallback: number): number {
  const value = rootStyle()?.getPropertyValue(name).trim() ?? "";
  const ms = value.endsWith("ms") ? parseFloat(value) : value.endsWith("s") ? parseFloat(value) * 1000 : Number.NaN;
  return Number.isFinite(ms) ? ms : fallback;
}

// Long enough for nine items to finish rising (8 × 24ms + 240ms), so taking the class off moves nothing.
const FIRST_PAINT_MS = 700;

/**
 * True from the first render where `ready` holds (a list's first paint with real items) for a
 * moment, then false for good: refetches, filters and new pages never replay an entrance.
 */
export function useFirstPaint(ready = true): boolean {
  const [started, setStarted] = useState(ready);
  const [over, setOver] = useState(false);
  // Set during render, so the class lands in the same commit as the items (no flash before it).
  if (ready && !started) setStarted(true);
  useEffect(() => {
    if (!started || over) return;
    const timer = window.setTimeout(() => setOver(true), FIRST_PAINT_MS);
    return () => window.clearTimeout(timer);
  }, [started, over]);
  return ready && started && !over;
}

/** Moves an indicator from where the last one sat to where it is now, by transform only (FLIP). */
function slideFrom(indicator: HTMLElement, from: DOMRect) {
  if (typeof indicator.animate !== "function" || !motionAllowed()) return;
  const to = indicator.getBoundingClientRect();
  // A wrapped tab row: jumping to another line reads better than a diagonal slide.
  if (!to.width || !from.width || Math.abs(from.top - to.top) > 2) return;
  const dx = from.left - to.left;
  const scale = from.width / to.width;
  if (Math.abs(dx) < 0.5 && Math.abs(scale - 1) < 0.01) return;
  indicator.animate([{ transform: `translateX(${dx}px) scaleX(${scale})` }, { transform: "none" }], {
    duration: durationToken("--ui-duration-base", 180),
    easing: rootStyle()?.getPropertyValue("--ui-ease-move").trim() || "ease-out",
  });
}

/**
 * Slides the active indicator of a tab list or segmented control (the element matching `selector`
 * inside the active item; give it origin-left) from the previously active one when the choice changes.
 */
export function useSlidingIndicator(ref: RefObject<HTMLElement | null>, selector: string) {
  useEffect(() => {
    const root = ref.current;
    if (!root || typeof MutationObserver === "undefined") return;
    let previous = root.querySelector<HTMLElement>(selector);
    const observer = new MutationObserver(() => {
      const current = root.querySelector<HTMLElement>(selector);
      if (current && previous && current !== previous && previous.isConnected) slideFrom(current, previous.getBoundingClientRect());
      previous = current;
    });
    observer.observe(root, { subtree: true, attributes: true, attributeFilter: ["data-state", "aria-checked"] });
    return () => observer.disconnect();
  }, [ref, selector]);
}
