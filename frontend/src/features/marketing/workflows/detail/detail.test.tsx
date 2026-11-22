import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { act, useState } from "react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { DetailShell } from "./DetailShell";
import { PeopleMultiSelect } from "./PeopleMultiSelect";
import { PersonSelect } from "./PersonSelect";
import { inRailOrder } from "./sections";

const people = [{ id: "u1", name: "Raghav" }, { id: "u2", name: "Vinay" }, { id: "u3", name: "Harika" }];

function Multi({ start = ["u1"], readOnly = false }: { start?: string[]; readOnly?: boolean }) {
  const [v, setV] = useState(start);
  return <div><PeopleMultiSelect label="Approvers" people={people} value={v} onChange={setV} readOnly={readOnly} /><output aria-label="stored">{v.join(",")}</output></div>;
}

describe("PeopleMultiSelect", () => {
  it("shows the chosen people as chips and removes one with its x", () => {
    render(<Multi start={["u1", "u2"]} />);
    expect(screen.getByText("Raghav")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Remove Vinay" }));
    expect(screen.getByLabelText("stored").textContent).toBe("u1");
    expect(screen.queryByText("Vinay")).toBeNull();
  });
  it("adds a person from the searchable list, with a tick on the chosen ones, and has no checkboxes", () => {
    render(<Multi />);
    fireEvent.click(screen.getByRole("button", { name: /Approvers: add or remove people/ }));
    expect(screen.getByRole("menuitemcheckbox", { name: "Raghav" })).toHaveAttribute("aria-checked", "true");
    fireEvent.change(screen.getByLabelText("Search Approvers"), { target: { value: "har" } });
    expect(screen.queryByRole("menuitemcheckbox", { name: "Vinay" })).toBeNull();
    fireEvent.click(screen.getByRole("menuitemcheckbox", { name: "Harika" }));
    expect(screen.getByLabelText("stored").textContent).toBe("u1,u3");
    expect(document.querySelector('input[type="checkbox"]')).toBeNull();
  });
  it("read only: chips without remove buttons and no dropdown", () => {
    render(<Multi readOnly />);
    expect(screen.getByText("Raghav")).toBeInTheDocument();
    expect(screen.queryByRole("button")).toBeNull();
  });
});

describe("PersonSelect", () => {
  it("is one select with a Not chosen entry", () => {
    let got = "";
    render(<PersonSelect label="Author" people={people} value="" onChange={(v) => { got = v; }} />);
    fireEvent.change(screen.getByLabelText("Author"), { target: { value: "u2" } });
    expect(got).toBe("u2");
    expect(within(screen.getByLabelText("Author")).getByText("Not chosen")).toBeInTheDocument();
  });
});

const spy = vi.hoisted(() => ({ cb: null as ((e: unknown[]) => void) | null }));

describe("section rail", () => {
  beforeEach(() => {
    spy.cb = null;
    vi.stubGlobal("IntersectionObserver", class { constructor(cb: (e: unknown[]) => void) { spy.cb = cb; } observe() { /* nothing */ } disconnect() { /* nothing */ } unobserve() { /* nothing */ } });
    Element.prototype.scrollIntoView = vi.fn();
    window.history.replaceState(null, "", "/");
  });
  afterEach(() => { cleanup(); vi.unstubAllGlobals(); vi.useRealTimers(); });
  const mk = (...labels: string[]) => labels.map((l) => ({ id: l, label: l, node: <p>{l} body</p> }));
  it("orders Summary first, the spec's core next, the type's own after, Notifications, New flow and Advanced last", () => {
    const out = inRailOrder(mk("Notifications", "Content template", "Workflow steps", "Identity", "Summary", "Destination and publishing", "People and approval", "Output goal and schedule", "Result goals", "Advanced", "New flow")).map((s) => s.label);
    expect(out).toEqual(["Summary", "Identity", "Output goal and schedule", "Result goals", "People and approval", "Workflow steps", "Content template", "Destination and publishing", "Notifications", "New flow", "Advanced"]);
  });
  it("shows every section at once in rail order, each in its own element, and offers Back", () => {
    render(<MemoryRouter><DetailShell header={<h1>Blog articles</h1>} sections={mk("Workflow steps", "Summary")} /></MemoryRouter>);
    expect(screen.getByText("Summary body")).toBeInTheDocument();
    expect(screen.getByText("Workflow steps body")).toBeInTheDocument();
    expect([...document.querySelectorAll("section[data-section]")].map((e) => e.getAttribute("data-section"))).toEqual(["Summary", "Workflow steps"]);
    expect(screen.getByRole("link", { name: /Back to Channels/ })).toHaveAttribute("href", "/marketing/workflows");
  });
  it("a rail click smooth-scrolls to that section, highlights it at once and sets the hash without a history entry", () => {
    const before = window.history.length;
    render(<MemoryRouter><DetailShell header={<h1>x</h1>} sections={mk("Summary", "Workflow steps")} /></MemoryRouter>);
    const rail = within(screen.getByRole("navigation", { name: "Sections" }));
    expect(rail.getByRole("button", { name: "Summary" })).toHaveAttribute("aria-current", "true");
    fireEvent.click(rail.getByRole("button", { name: "Workflow steps" }));
    const scroll = Element.prototype.scrollIntoView as unknown as ReturnType<typeof vi.fn>;
    expect(scroll.mock.contexts[scroll.mock.contexts.length - 1]).toBe(document.getElementById("section-workflow-steps"));
    expect(scroll.mock.calls[scroll.mock.calls.length - 1][0]).toMatchObject({ behavior: "smooth", block: "start" });
    expect(rail.getByRole("button", { name: "Workflow steps" })).toHaveAttribute("aria-current", "true");
    expect(window.location.hash).toBe("#section-workflow-steps");
    expect(window.history.length).toBe(before);
  });
  it("the narrow-screen dropdown jumps too and follows the scroll", () => {
    render(<MemoryRouter><DetailShell header={<h1>x</h1>} sections={mk("Summary", "Workflow steps")} /></MemoryRouter>);
    fireEvent.change(screen.getByLabelText("Section"), { target: { value: "Workflow steps" } });
    expect((screen.getByLabelText("Section") as HTMLSelectElement).value).toBe("Workflow steps");
    expect((Element.prototype.scrollIntoView as unknown as ReturnType<typeof vi.fn>).mock.calls.length).toBeGreaterThan(0);
  });
  it("opens at the section named by the open parameter (and at a #hash)", () => {
    render(<MemoryRouter><DetailShell header={<h1>x</h1>} sections={mk("Summary", "Workflow steps")} initial="Workflow steps" /></MemoryRouter>);
    const scroll = Element.prototype.scrollIntoView as unknown as ReturnType<typeof vi.fn>;
    expect(scroll.mock.contexts[scroll.mock.contexts.length - 1]).toBe(document.getElementById("section-workflow-steps"));
    expect(within(screen.getByRole("navigation", { name: "Sections" })).getByRole("button", { name: "Workflow steps" })).toHaveAttribute("aria-current", "true");
  });
  it("the highlighted rail item follows the scroll, not while a click-scroll runs, and the last section wins at the bottom of the page", () => {
    render(<MemoryRouter><DetailShell header={<h1>x</h1>} sections={mk("Summary", "Identity", "Workflow steps")} /></MemoryRouter>);
    const rect = (id: string, top: number, bottom = top + 300) => vi.spyOn(document.getElementById(id)!, "getBoundingClientRect").mockReturnValue({ top, bottom } as DOMRect);
    rect("section-summary", -400); rect("section-identity", 40); rect("section-workflow-steps", 900, 1200);
    act(() => spy.cb?.([]));
    const rail = within(screen.getByRole("navigation", { name: "Sections" }));
    expect(rail.getByRole("button", { name: "Identity" })).toHaveAttribute("aria-current", "true");
    rect("section-workflow-steps", 400, window.innerHeight - 10); // the page ends here: the last section is the one in view
    act(() => spy.cb?.([]));
    expect(rail.getByRole("button", { name: "Workflow steps" })).toHaveAttribute("aria-current", "true");
    fireEvent.click(rail.getByRole("button", { name: "Summary" }));
    rect("section-identity", 40);
    act(() => spy.cb?.([]));
    expect(rail.getByRole("button", { name: "Summary" })).toHaveAttribute("aria-current", "true"); // the click's scroll is still running
  });
  it("a tall section with no intersection event: scrolling alone still updates the highlight (the observer only fires on threshold crossings)", () => {
    vi.useFakeTimers();
    vi.stubGlobal("requestAnimationFrame", (cb: () => void) => window.setTimeout(cb, 16));
    vi.stubGlobal("cancelAnimationFrame", (id: number) => window.clearTimeout(id));
    render(<MemoryRouter><DetailShell header={<h1>x</h1>} sections={mk("Summary", "Output goal and schedule", "Workflow steps")} /></MemoryRouter>);
    const rail = within(screen.getByRole("navigation", { name: "Sections" }));
    expect(rail.getByRole("button", { name: "Summary" })).toHaveAttribute("aria-current", "true");
    const rect = (id: string, top: number, bottom = top + 3000) => vi.spyOn(document.getElementById(id)!, "getBoundingClientRect").mockReturnValue({ top, bottom } as DOMRect);
    rect("section-summary", -3200, -200); rect("section-output-goal-and-schedule", -150); rect("section-workflow-steps", 3000, 6000); // a very tall section is passing the top line
    act(() => { document.dispatchEvent(new Event("scroll")); document.dispatchEvent(new Event("scroll")); vi.advanceTimersByTime(20); }); // no IntersectionObserver callback at all; two events in one frame cost one read
    expect(rail.getByRole("button", { name: "Output goal and schedule" })).toHaveAttribute("aria-current", "true");
    expect((screen.getByLabelText("Section") as HTMLSelectElement).value).toBe("Output goal and schedule"); // the compact dropdown follows too
    rect("section-output-goal-and-schedule", -3300, -300); rect("section-workflow-steps", 20, 3020);
    act(() => { window.dispatchEvent(new Event("resize")); vi.advanceTimersByTime(20); });
    expect(rail.getByRole("button", { name: "Workflow steps" })).toHaveAttribute("aria-current", "true");
  });
  it("a load jump to a mid-list section (?open=) stays highlighted while layout settles, is re-asserted, and hands over to the page once the person scrolls", () => {
    vi.useFakeTimers();
    render(<MemoryRouter><DetailShell header={<h1>x</h1>} sections={mk("Summary", "Identity", "People and approval", "Workflow steps", "Advanced")} initial="Workflow steps" /></MemoryRouter>);
    const rail = within(screen.getByRole("navigation", { name: "Sections" }));
    const scroll = Element.prototype.scrollIntoView as unknown as ReturnType<typeof vi.fn>;
    const target = document.getElementById("section-workflow-steps");
    expect(rail.getByRole("button", { name: "Workflow steps" })).toHaveAttribute("aria-current", "true");
    const rect = (id: string, top: number) => vi.spyOn(document.getElementById(id)!, "getBoundingClientRect").mockReturnValue({ top, bottom: top + 400 } as DOMRect);
    rect("section-summary", -1500); rect("section-identity", -1100); rect("section-people-and-approval", -20); rect("section-workflow-steps", 380); rect("section-advanced", 800); // the page is still settling: geometry says the section above
    act(() => spy.cb?.([]));
    act(() => { document.dispatchEvent(new Event("scroll")); vi.advanceTimersByTime(20); });
    expect(rail.getByRole("button", { name: "Workflow steps" })).toHaveAttribute("aria-current", "true"); // not one section behind
    const before = scroll.mock.calls.length;
    act(() => { vi.advanceTimersByTime(1100); });
    expect(scroll.mock.calls.length).toBeGreaterThan(before); // landed on the target again once the layout settled
    expect(scroll.mock.contexts[scroll.mock.contexts.length - 1]).toBe(target);
    act(() => { window.dispatchEvent(new Event("wheel")); });
    act(() => spy.cb?.([]));
    expect(rail.getByRole("button", { name: "People and approval" })).toHaveAttribute("aria-current", "true"); // the person scrolled: the page decides again
  });
});
