import { render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { Tabs, TabsList, TabsTrigger } from "./overlay";

const TABS = ["Overview", "Activity", "Calls", "Outreach", "Tasks", "History"];

function show(active: string) {
  return render(
    <Tabs defaultValue={active}>
      <TabsList aria-label="Record">
        {TABS.map((tab) => (
          <TabsTrigger key={tab} value={tab}>
            {tab}
          </TabsTrigger>
        ))}
      </TabsList>
    </Tabs>,
  );
}

describe("TabsList", () => {
  afterEach(() => vi.restoreAllMocks());

  it("scrolls sideways instead of wrapping onto a second row", () => {
    show("Overview");
    const row = screen.getByRole("tablist");
    expect(row.className).toContain("overflow-x-auto");
    expect(row.className).not.toContain("flex-wrap");
    expect(screen.getByRole("tab", { name: "History" }).className).toContain("shrink-0");
  });

  it("starts with a deep-linked tab in view when the row is wider than its space", () => {
    // jsdom has no layout: a 300 px row of six 100 px tabs, with History at 500 px.
    vi.spyOn(HTMLElement.prototype, "scrollWidth", "get").mockReturnValue(600);
    vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockReturnValue(300);
    vi.spyOn(HTMLElement.prototype, "offsetWidth", "get").mockReturnValue(100);
    vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockImplementation(function (this: HTMLElement) {
      const left = this.getAttribute("role") === "tab" ? TABS.indexOf(this.textContent ?? "") * 100 : 0;
      return { left, right: left + 100, top: 0, bottom: 36, width: 100, height: 36, x: left, y: 0, toJSON: () => ({}) } as DOMRect;
    });
    show("History");
    // Centred: 500 - (300 - 100) / 2 = 400.
    expect(screen.getByRole("tablist").scrollLeft).toBe(400);
  });
});
