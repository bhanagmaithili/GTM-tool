import { useEffect, useMemo, useRef, useState } from "react";

import { cn } from "@/shared/lib/cn";

export interface NavSection {
  /** Unique among the bar's chips. */
  key: string;
  label: string;
  /** How many things are in it. 0 hides the chip; leave it out for a section with no count (a plan, a team). */
  count?: number | null;
  /** Something is overdue, or can't go without the person: the number turns orange. */
  urgent?: boolean;
  /** The element id it jumps to. The key when not given. Several chips may share one place (a list's tabs). */
  anchor?: string;
  /** Highlighted while its place is the one in view. Chips that share a place say which of them is selected. */
  current?: boolean;
  /** Runs before the jump, e.g. to show the right tab. Return "handled" when it does the scrolling itself. */
  onSelect?: () => void | "handled";
}

/** Put on whatever a chip jumps to, so the bar doesn't hide its title. */
export const NAV_TARGET = "scroll-mt-14";

/** A section counts as the one being read once its top is this far down the visible page (a share of the window, at least a little below the bar). On a tall screen a short last section can never reach the bar before the page ends. */
const READING_LINE = 0.35;
const BAR_GAP = 12;

/** The sections of this page that have something in them, each with how many, always in view: a click goes straight there. Fewer than two and it isn't shown. */
export function SectionNav({ sections, label = "Sections on this page", className }: { sections: NavSection[]; label?: string; className?: string }) {
  const shown = useMemo(() => sections.filter((section) => section.count == null || section.count > 0), [sections]);
  const [active, setActive] = useState<string | null>(null);
  const bar = useRef<HTMLElement>(null);
  const row = useRef<HTMLDivElement>(null);
  const anchors = useMemo(() => [...new Set(shown.map((section) => section.anchor ?? section.key))], [shown]);

  // Whichever place has most recently passed under the bar. Any scroller, since the page may be inside one.
  useEffect(() => {
    let frame = 0;
    const find = () => {
      frame = 0;
      const below = bar.current?.getBoundingClientRect().bottom ?? 0;
      const line = below + Math.max(BAR_GAP, (window.innerHeight - below) * READING_LINE);
      // The place under the bar that began most recently. Not the last in the list: a side column's block sits beside the main one, so list order and page order differ.
      let current: string | null = null;
      let best = -Infinity;
      let spanning = false;
      for (const id of anchors) {
        const box = document.getElementById(id)?.getBoundingClientRect();
        if (!box || box.top > line) continue;
        const under = box.bottom > line;
        if ((under && !spanning) || (under === spanning && box.top > best)) {
          current = id;
          best = box.top;
          spanning = under;
        }
      }
      setActive(current ?? anchors[0] ?? null);
    };
    const queue = () => {
      if (!frame) frame = window.requestAnimationFrame(find);
    };
    find();
    document.addEventListener("scroll", queue, true);
    window.addEventListener("resize", queue);
    return () => {
      document.removeEventListener("scroll", queue, true);
      window.removeEventListener("resize", queue);
      if (frame) window.cancelAnimationFrame(frame);
    };
  }, [anchors]);

  // Keep the highlighted chip in view when the row scrolls sideways.
  useEffect(() => {
    const chip = row.current?.querySelector<HTMLElement>("[aria-current='true']");
    const box = row.current;
    if (!chip || !box) return;
    if (chip.offsetLeft < box.scrollLeft) box.scrollLeft = chip.offsetLeft - 8;
    else if (chip.offsetLeft + chip.offsetWidth > box.scrollLeft + box.clientWidth) box.scrollLeft = chip.offsetLeft + chip.offsetWidth - box.clientWidth + 18;
  }, [active, shown]);

  if (shown.length < 2) return null;
  const go = (section: NavSection, event: React.MouseEvent) => {
    event.preventDefault();
    if (section.onSelect?.() === "handled") return;
    const target = document.getElementById(section.anchor ?? section.key);
    const calm = typeof window.matchMedia === "function" && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    // After the tab (if any) has changed what is on the page.
    window.requestAnimationFrame(() => target?.scrollIntoView?.({ behavior: calm ? "auto" : "smooth", block: "start" }));
  };
  return (
    <nav ref={bar} aria-label={label} data-tour="section-nav" className={cn("sticky top-0 z-20 -mx-4 flex items-center gap-3 border-b border-line bg-surface px-4 py-2 md:-mx-6 md:px-6", className)}>
      <span className="shrink-0 text-xs whitespace-nowrap text-fg-muted max-sm:hidden">{shown.length} sections</span>
      <div ref={row} className="flex min-w-0 gap-1.5 overflow-x-auto pr-4 [mask-image:linear-gradient(90deg,#000_94%,transparent)] [scrollbar-width:none]">
        {shown.map((section) => {
          const anchor = section.anchor ?? section.key;
          const here = anchor === active && section.current !== false;
          return (
            <a
              key={section.key}
              href={`#${anchor}`}
              aria-current={here ? "true" : undefined}
              onClick={(event) => go(section, event)}
              className={cn(
                "inline-flex shrink-0 items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs whitespace-nowrap transition-colors",
                here ? "border-accent bg-accent-soft text-accent" : "border-line bg-surface text-fg hover:bg-surface-hover",
              )}
            >
              {section.label}
              {section.count != null ? (
                <span className={cn("rounded-full px-1.5 tabular-nums", section.urgent ? "bg-warning-soft font-medium text-warning" : "bg-surface-overlay text-fg-muted")}>{section.count}</span>
              ) : null}
            </a>
          );
        })}
      </div>
    </nav>
  );
}
