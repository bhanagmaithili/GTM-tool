import { useCallback, useEffect, useRef, useState } from "react";

/** The id a section's element carries and the address hash that jumps to it ("People and approval" is #section-people-and-approval). */
export const domIdOf = (id: string) => `section-${id.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "")}`;

const BAND = 96; // px from the top of the screen that count as "the section at the top"
const LOCK_MS = 1000; // a rail click's scroll in progress: the observer leaves the highlight alone until it ends

const behavior = (): ScrollBehavior => (typeof window.matchMedia === "function" && window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth");

/** Scrollspy for a page of stacked sections. `ids` are the section ids in rail order. Returns the id of the section in view and jump(): smooth-scroll to a section (plain scroll under reduced motion), highlight it at once, ignore the observer while the scroll runs and set the hash with replaceState (no history entry). On load a #hash, else `initial` (the ?open= parameter), scrolls to its section; `initial` changing later (a Summary link) scrolls again. */
export function useSectionSpy(ids: string[], initial?: string) {
  const [active, setActive] = useState(ids[0] ?? "");
  const locked = useRef(false);
  const pinned = useRef<string | null>(null); // the target of a load jump (#hash or ?open=): it stays highlighted until the person scrolls or clicks, however layout shifts while the page settles
  const timer = useRef<number | undefined>(undefined);
  const joined = ids.join("|");

  const pick = useCallback(() => {
    if (locked.current || pinned.current) return;
    const list = joined ? joined.split("|") : [];
    let current = list[0] ?? "";
    for (const id of list) {
      const el = document.getElementById(domIdOf(id));
      if (el && el.getBoundingClientRect().top <= BAND) current = id;
    }
    const last = list.length ? document.getElementById(domIdOf(list[list.length - 1])) : null;
    if (last && last.getBoundingClientRect().bottom <= window.innerHeight + 2 && list.length > 1) current = list[list.length - 1]; // the page ends before the last section reaches the top
    setActive(current);
  }, [joined]);

  useEffect(() => {
    if (typeof IntersectionObserver === "undefined") return;
    const observer = new IntersectionObserver(pick, { rootMargin: `-${BAND}px 0px -55% 0px`, threshold: [0, 0.01, 0.25, 0.5, 1] });
    for (const id of joined ? joined.split("|") : []) {
      const el = document.getElementById(domIdOf(id));
      if (el) observer.observe(el);
    }
    return () => observer.disconnect();
  }, [joined, pick]);

  // The observer only fires when a section crosses a threshold: in a small viewport a tall section keeps a constant ratio while it passes the top line, so the highlight would go stale. A passive, frame-throttled scroll listener (capturing, so a nested scroll container counts too) and a resize listener read the same positions.
  useEffect(() => {
    let frame = 0;
    const onMove = () => {
      if (frame) return;
      frame = window.requestAnimationFrame(() => { frame = 0; pick(); });
    };
    document.addEventListener("scroll", onMove, { capture: true, passive: true });
    window.addEventListener("resize", onMove, { passive: true });
    return () => {
      document.removeEventListener("scroll", onMove, { capture: true });
      window.removeEventListener("resize", onMove);
      if (frame) window.cancelAnimationFrame(frame);
    };
  }, [pick]);

  const jump = useCallback((id: string) => {
    const el = document.getElementById(domIdOf(id));
    if (!el) return;
    pinned.current = null;
    locked.current = true;
    window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => { locked.current = false; }, LOCK_MS);
    setActive(id);
    el.scrollIntoView?.({ behavior: behavior(), block: "start" });
    window.history.replaceState(window.history.state, "", `#${domIdOf(id)}`);
  }, []);

  const first = useRef(true);
  useEffect(() => {
    const hash = first.current ? window.location.hash.replace(/^#/, "") : "";
    const byHash = joined.split("|").find((id) => domIdOf(id) === hash);
    const target = byHash ?? (initial && joined.split("|").includes(initial) ? initial : undefined);
    first.current = false;
    if (!target) return;
    const go = () => document.getElementById(domIdOf(target))?.scrollIntoView?.({ block: "start" });
    pinned.current = target;
    setActive(target);
    go();
    const settle = [window.setTimeout(() => { if (pinned.current === target) go(); }, 400), window.setTimeout(() => { if (pinned.current === target) go(); }, LOCK_MS)]; // the content above may still be loading: land on the target again
    return () => settle.forEach((t) => window.clearTimeout(t));
  }, [joined, initial]);

  useEffect(() => {
    const release = () => { pinned.current = null; };
    const events = ["wheel", "touchmove", "keydown", "pointerdown"] as const;
    for (const name of events) window.addEventListener(name, release, { passive: true });
    return () => { for (const name of events) window.removeEventListener(name, release); };
  }, []);

  useEffect(() => () => window.clearTimeout(timer.current), []);
  return { active, jump };
}
