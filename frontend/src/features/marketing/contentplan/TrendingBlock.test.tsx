import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { TrendingBlock } from "./TrendingBlock";
import type { TrendingResult } from "./planApi";

const h = vi.hoisted(() => ({ find: vi.fn(), result: null as TrendingResult | null, fail: null as unknown }));
vi.mock("./planApi", () => ({
  useFindTrending: () => ({ isPending: false, mutate: (topic: string | null, opts: { onSuccess: (r: TrendingResult) => void; onError: (e: unknown) => void }) => { h.find(topic); if (h.fail) opts.onError(h.fail); else if (h.result) opts.onSuccess(h.result); } }),
}));

const result = (more: Partial<TrendingResult> = {}): TrendingResult => ({ items: [{ title: "NVIDIA unveils new AI chips", url: "https://news1.com/a", source: "news1.com", published: "2 days ago", snippet: "About the launch.", matched: "AI news" }], searches: 3, calls_left_today: 47, daily_cap: 50, note: null, ...more });

describe("TrendingBlock", () => {
  beforeEach(() => { h.find.mockReset(); h.result = null; h.fail = null; });
  it("is for a LinkedIn channel only", () => {
    expect(render(<TrendingBlock channel="Blog articles" topic={null} onTopic={vi.fn()} />).container.textContent).toBe("");
    render(<TrendingBlock channel="LinkedIn company page" topic={null} onTopic={vi.fn()} />);
    expect(screen.getByRole("button", { name: "Find trending topics" })).toBeTruthy();
  });
  it("searches only when clicked, sends the typed topic, lists what was found and a click fills the topic", async () => {
    h.result = result();
    const onTopic = vi.fn();
    render(<TrendingBlock channel="LinkedIn founder and leader posts" topic="  AI agents " onTopic={onTopic} />);
    expect(h.find).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole("button", { name: "Find trending topics" }));
    expect(h.find).toHaveBeenCalledWith("AI agents");
    expect(screen.getByRole("link", { name: "NVIDIA unveils new AI chips" }).getAttribute("href")).toBe("https://news1.com/a");
    expect(screen.getByText("47 searches left today.")).toBeTruthy();
    await userEvent.click(screen.getByRole("button", { name: "Use as topic" }));
    expect(onTopic).toHaveBeenCalledWith("NVIDIA unveils new AI chips");
  });
  it("says why when the search is refused or finds nothing", async () => {
    h.result = result({ items: [], note: "Nothing recent was found." });
    const first = render(<TrendingBlock channel="LinkedIn company page" topic={null} onTopic={vi.fn()} />);
    await userEvent.click(screen.getByRole("button", { name: "Find trending topics" }));
    expect(screen.getByText(/Nothing recent was found\./)).toBeTruthy();
    first.unmount();
    h.fail = new Error("x");
    render(<TrendingBlock channel="LinkedIn company page" topic={null} onTopic={vi.fn()} />);
    await userEvent.click(screen.getByRole("button", { name: "Find trending topics" }));
    expect(screen.getByRole("alert").textContent).toContain("could not be searched");
  });
});
