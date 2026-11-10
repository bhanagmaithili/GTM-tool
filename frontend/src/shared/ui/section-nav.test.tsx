import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { SectionNav, type NavSection } from "./section-nav";

function page(sections: NavSection[]) {
  return render(
    <>
      <SectionNav sections={sections} />
      {sections.map((section) => (
        <section key={section.key} id={section.anchor ?? section.key}>
          {section.label}
        </section>
      ))}
    </>,
  );
}

const THREE: NavSection[] = [
  { key: "a", label: "Alpha", count: 4 },
  { key: "b", label: "Beta", count: 0 },
  { key: "c", label: "Gamma", count: 12, urgent: true },
  { key: "d", label: "Plan" },
];

describe("SectionNav", () => {
  afterEach(() => vi.restoreAllMocks());

  it("lists only the sections that have something in them, with their counts, and says how many", () => {
    page(THREE);
    const nav = screen.getByRole("navigation", { name: "Sections on this page" });
    expect(nav).toHaveTextContent("3 sections");
    expect(screen.getByRole("link", { name: /Alpha\s*4/ })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Gamma\s*12/ })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Plan" })).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /Beta/ })).toBeNull();
  });

  it("isn't shown for one section, or none", () => {
    const { container } = page([{ key: "a", label: "Alpha", count: 3 }, { key: "b", label: "Beta", count: 0 }]);
    expect(container.querySelector("nav")).toBeNull();
  });

  it("keeps the order it was given", () => {
    page(THREE);
    expect(screen.getAllByRole("link").map((link) => link.textContent?.replace(/\d+$/, ""))).toEqual(["Alpha", "Gamma", "Plan"]);
  });

  it("jumps to the section on a click, after running what the chip asks for first", () => {
    const calls: string[] = [];
    const scrolled = vi.fn(() => calls.push("scrolled"));
    window.HTMLElement.prototype.scrollIntoView = scrolled;
    vi.spyOn(window, "requestAnimationFrame").mockImplementation((run) => {
      run(0);
      return 0;
    });
    page([{ key: "a", label: "Alpha", count: 2, onSelect: () => void calls.push("selected") }, { key: "c", label: "Gamma", count: 1 }]);
    fireEvent.click(screen.getByRole("link", { name: /Alpha/ }));
    expect(calls).toEqual(["selected", "scrolled"]);
  });

  it("leaves the jump to a chip that does its own scrolling", () => {
    const scrolled = vi.fn();
    window.HTMLElement.prototype.scrollIntoView = scrolled;
    page([{ key: "a", label: "Alpha", count: 2, onSelect: () => "handled" }, { key: "c", label: "Gamma", count: 1 }]);
    fireEvent.click(screen.getByRole("link", { name: /Alpha/ }));
    expect(scrolled).not.toHaveBeenCalled();
  });

  it("marks the urgent number, and the chip the person is at", () => {
    // The page is scrolled so that Alpha is under the bar, and Gamma and Plan are further down.
    const tops: Record<string, number> = { a: 10, c: 500, d: 900 };
    vi.spyOn(Element.prototype, "getBoundingClientRect").mockImplementation(function (this: Element) {
      const top = tops[this.id] ?? 0;
      return { top, bottom: this.tagName === "NAV" ? 40 : top + 100, left: 0, right: 0, width: 0, height: 0, x: 0, y: top, toJSON: () => ({}) };
    });
    page(THREE);
    expect(screen.getByText("12").className).toContain("text-warning");
    expect(screen.getByRole("link", { name: /Alpha/ })).toHaveAttribute("aria-current", "true");
    expect(screen.getByRole("link", { name: /Gamma/ })).not.toHaveAttribute("aria-current");
  });

  it("highlights the place being read, not one that is beside it and already above the bar", () => {
    // Plan sits in a side column: it began above the bar and is still tall enough to be under it. Beta, the long list in the middle, began later and is the one in view.
    const tops: Record<string, number> = { a: -900, c: -300, d: -600 };
    const bottoms: Record<string, number> = { a: -800, c: 600, d: 400 };
    vi.spyOn(Element.prototype, "getBoundingClientRect").mockImplementation(function (this: Element) {
      const top = tops[this.id] ?? 0;
      return { top, bottom: this.tagName === "NAV" ? 40 : bottoms[this.id] ?? top + 100, left: 0, right: 0, width: 0, height: 0, x: 0, y: top, toJSON: () => ({}) };
    });
    page(THREE);
    expect(screen.getByRole("link", { name: /Gamma/ })).toHaveAttribute("aria-current", "true");
    expect(screen.getByRole("link", { name: /Plan/ })).not.toHaveAttribute("aria-current");
  });

  it("lights the last section while it is still low on a tall screen, before it could reach the bar", () => {
    // 1000px-high window: Gamma began at 300, well under the bar but within a third of the way down, so it is the one being read. Plan is further down and not yet.
    const tops: Record<string, number> = { a: -700, c: 300, d: 900 };
    vi.spyOn(window, "innerHeight", "get").mockReturnValue(1000);
    vi.spyOn(Element.prototype, "getBoundingClientRect").mockImplementation(function (this: Element) {
      const top = tops[this.id] ?? 0;
      return { top, bottom: this.tagName === "NAV" ? 40 : top + 400, left: 0, right: 0, width: 0, height: 0, x: 0, y: top, toJSON: () => ({}) };
    });
    page(THREE);
    expect(screen.getByRole("link", { name: /Gamma/ })).toHaveAttribute("aria-current", "true");
    expect(screen.getByRole("link", { name: /Alpha/ })).not.toHaveAttribute("aria-current");
    expect(screen.getByRole("link", { name: /Plan/ })).not.toHaveAttribute("aria-current");
  });

  it("scrolls sideways in one row instead of wrapping", () => {
    page(THREE);
    const chips = screen.getAllByRole("link")[0].parentElement!;
    expect(chips.className).toContain("overflow-x-auto");
    expect(chips.className).not.toContain("flex-wrap");
    expect(screen.getByText("3 sections").className).toContain("max-sm:hidden");
  });

  it("lets chips share one place and say which of them is selected", () => {
    page([
      { key: "approve", label: "Approve", count: 2, anchor: "queue", current: false },
      { key: "do", label: "Do", count: 5, anchor: "queue", current: true },
    ]);
    expect(screen.getByRole("link", { name: /Do/ })).toHaveAttribute("aria-current", "true");
    expect(screen.getByRole("link", { name: /Approve/ })).not.toHaveAttribute("aria-current");
  });
});
