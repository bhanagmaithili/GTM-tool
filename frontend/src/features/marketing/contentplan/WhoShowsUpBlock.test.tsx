import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { SlotItem } from "./planApi";
import type { WhoShowsUpResult } from "./researchToolsApi";
import { WhoShowsUpBlock } from "./WhoShowsUpBlock";

const h = vi.hoisted(() => ({ find: vi.fn(), result: null as WhoShowsUpResult | null, fail: null as unknown }));
vi.mock("./researchToolsApi", () => ({
  useWhoShowsUp: () => ({ isPending: false, mutate: (topic: string, opts: { onSuccess: (r: WhoShowsUpResult) => void; onError: (e: unknown) => void }) => { h.find(topic); if (h.fail) opts.onError(h.fail); else opts.onSuccess(h.result as WhoShowsUpResult); } }),
}));

const slot = (more: Partial<SlotItem> = {}) => ({ slot_state: "to_plan", project: false, ...more }) as SlotItem;
const found = (more: Partial<WhoShowsUpResult> = {}): WhoShowsUpResult => ({
  items: [
    { title: "Rocketlane guide", url: "https://rocketlane.com/a", site: "rocketlane.com", kind: "competitor", competitor: "Rocketlane" },
    { title: "Gartner report", url: "https://gartner.com/b", site: "gartner.com", kind: "other", competitor: null },
  ],
  ai_gaps: [{ prompt: "Best implementation automation tool?", engine: "ChatGPT", cited_instead: ["Rocketlane"] }],
  beacon_found: false, searches: 2, calls_left_today: 48, daily_cap: 50, note: null, ...more,
});

describe("WhoShowsUpBlock", () => {
  beforeEach(() => { h.find.mockReset(); h.result = null; h.fail = null; });
  it("needs a topic first, and is hidden for a started slot and a project", () => {
    render(<WhoShowsUpBlock item={slot()} topic={null} />);
    expect((screen.getByRole("button", { name: "Check who shows up" }) as HTMLButtonElement).disabled).toBe(true);
    expect(render(<WhoShowsUpBlock item={slot({ slot_state: "triggered" })} topic="x" />).container.textContent).toBe("");
    expect(render(<WhoShowsUpBlock item={slot({ project: true })} topic="x" />).container.textContent).toBe("");
  });
  it("searches only when clicked, marks competitors, says whether Beacon shows up and lists the AI answer gaps", async () => {
    h.result = found();
    render(<WhoShowsUpBlock item={slot()} topic=" SaaS implementation " />);
    expect(h.find).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole("button", { name: "Check who shows up" }));
    expect(h.find).toHaveBeenCalledWith("SaaS implementation");
    expect(screen.getByText("Beacon does not show up for this topic.")).toBeTruthy();
    expect(screen.getByText("Rocketlane")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Gartner report" })).toBeTruthy();
    expect(screen.getByText(/cited instead: Rocketlane/)).toBeTruthy();
    expect(screen.getByText("48 searches left today.")).toBeTruthy();
  });
  it("says when Beacon shows up, and shows one plain error when the search fails", async () => {
    h.result = found({ beacon_found: true, ai_gaps: [] });
    const first = render(<WhoShowsUpBlock item={slot()} topic="x" />);
    await userEvent.click(screen.getByRole("button", { name: "Check who shows up" }));
    expect(screen.getByText("Beacon shows up for this topic.")).toBeTruthy();
    first.unmount();
    h.fail = new Error("no");
    render(<WhoShowsUpBlock item={slot()} topic="x" />);
    await userEvent.click(screen.getByRole("button", { name: "Check who shows up" }));
    expect(screen.getByRole("alert").textContent).toContain("could not be searched");
  });
});
