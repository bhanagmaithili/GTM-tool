import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { SlotBrief, SlotItem } from "./planApi";
import type { PublishedList } from "./researchToolsApi";
import { RepurposeBlock } from "./RepurposeBlock";
import { repurposed } from "./repurpose";

const h = vi.hoisted(() => ({ data: null as PublishedList | null }));
vi.mock("./researchToolsApi", () => ({ usePublished: () => ({ data: h.data, isLoading: false, isError: false }) }));
vi.mock("./PersonTopics", () => ({ PersonTopics: ({ person }: { person: { name: string } }) => <p>Topics for {person.name}</p> }));

const slot = (more: Partial<SlotItem> = {}) => ({ slot_state: "to_plan", project: false, channel: "LinkedIn company page", ...more }) as SlotItem;
const EMPTY = { notes: "", proof_text: [] } as unknown as SlotBrief;
const BLOG = { piece_id: "p1", title: "Why implementations run late", kind: "article", url: "https://beacon.li/blog/late", published_on: "2026-11-30", facts: ["Acme cut go-live time by 40%"] };
const list = (): PublishedList => ({ items: [BLOG], people: [{ id: "u1", name: "Deepak", topics: ["AI engineering"] }, { id: "u2", name: "Harsha", topics: [] }], window_days: 14 });

describe("RepurposeBlock", () => {
  beforeEach(() => { h.data = list(); });
  it("is for a LinkedIn slot that has not started only", () => {
    expect(render(<RepurposeBlock item={slot({ channel: "Blog articles" })} brief={EMPTY} onFill={vi.fn()} />).container.textContent).toBe("");
    expect(render(<RepurposeBlock item={slot({ slot_state: "triggered" })} brief={EMPTY} onFill={vi.fn()} />).container.textContent).toBe("");
  });
  it("lists the published pieces and an angle fills the brief with the source and the facts, without saving anything", async () => {
    const onFill = vi.fn();
    render(<RepurposeBlock item={slot()} brief={EMPTY} onFill={onFill} />);
    expect(screen.getByRole("link", { name: "Why implementations run late" }).getAttribute("href")).toBe("https://beacon.li/blog/late");
    await userEvent.click(screen.getByRole("button", { name: "Carousel outline: Why implementations run late" }));
    const patch = onFill.mock.calls[0][0];
    expect(patch.topic).toBe("Why implementations run late");
    expect(patch.angle).toMatch(/^Carousel outline: A carousel of 6 to 8 slides/);
    expect(patch.notes).toContain("https://beacon.li/blog/late");
    expect(patch.proof_text).toEqual(["Acme cut go-live time by 40%"]);
    expect(patch.cta).toBe("Read the full piece");
  });
  it("a founder post offers the person angles and writes it as the chosen person with their topics", async () => {
    const onFill = vi.fn();
    render(<RepurposeBlock item={slot({ channel: "LinkedIn founder and leader posts" })} brief={EMPTY} onFill={onFill} />);
    expect(screen.queryByRole("button", { name: /Carousel outline/ })).toBeNull();
    await userEvent.selectOptions(screen.getByLabelText("Who is this post for?"), "u1");
    expect(screen.getByText("Topics for Deepak")).toBeTruthy();
    await userEvent.click(screen.getByRole("button", { name: "One point from it: Why implementations run late" }));
    expect(onFill.mock.calls[0][0].angle).toMatch(/Write it as Deepak\. They speak on: AI engineering\./);
  });
  it("says so when nothing was published", () => {
    h.data = { ...list(), items: [] };
    render(<RepurposeBlock item={slot()} brief={EMPTY} onFill={vi.fn()} />);
    expect(screen.getByText(/Nothing with a web address was published/)).toBeTruthy();
  });
});

describe("repurposed", () => {
  it("replaces an earlier source line, keeps the author's notes and proof points, and never passes ten proof points", () => {
    const earlier = { notes: "Keep it light\nRepurposed from “Old” (Blog, 2026-11-01): https://old", proof_text: ["Our own proof"] } as SlotBrief;
    const out = repurposed(earlier, BLOG, ["Poll", "x"], null);
    expect(out.notes).toBe("Keep it light\nRepurposed from “Why implementations run late” (Blog, 2026-11-30): https://beacon.li/blog/late");
    expect(out.proof_text).toEqual(["Our own proof", "Acme cut go-live time by 40%"]);
  });
});
