import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { SlotItem } from "./planApi";
import type { TrendsResult } from "./researchToolsApi";
import { TrendsBlock } from "./TrendsBlock";

const h = vi.hoisted(() => ({ find: vi.fn(), result: null as TrendsResult | null, fail: null as unknown }));
vi.mock("./researchToolsApi", () => ({
  useFindTrends: () => ({ isPending: false, mutate: (topic: string, opts: { onSuccess: (r: TrendsResult) => void; onError: (e: unknown) => void }) => { h.find(topic); if (h.fail) opts.onError(h.fail); else opts.onSuccess(h.result as TrendsResult); } }),
}));

const slot = (more: Partial<SlotItem> = {}) => ({ slot_state: "to_plan", project: false, ...more }) as SlotItem;
const found = (more: Partial<TrendsResult> = {}): TrendsResult => ({
  direction: "rising", change_pct: 100,
  rising: [{ query: "ai implementation agents", value: "+250%" }], top: [{ query: "saas implementation", value: "100" }],
  searches: 2, calls_left_today: 3, daily_limit: 5, note: null, ...more,
});

describe("TrendsBlock", () => {
  beforeEach(() => { h.find.mockReset(); h.result = null; h.fail = null; });
  it("needs a topic first, and is hidden for a started slot and a project", () => {
    render(<TrendsBlock item={slot()} topic={null} onTopic={vi.fn()} />);
    expect((screen.getByRole("button", { name: "Check trends" }) as HTMLButtonElement).disabled).toBe(true);
    expect(render(<TrendsBlock item={slot({ slot_state: "triggered" })} topic="x" onTopic={vi.fn()} />).container.textContent).toBe("");
    expect(render(<TrendsBlock item={slot({ project: true })} topic="x" onTopic={vi.fn()} />).container.textContent).toBe("");
  });
  it("searches only when clicked, says rising or falling, lists related searches and Use as topic fills the topic", async () => {
    h.result = found();
    const onTopic = vi.fn();
    render(<TrendsBlock item={slot()} topic=" SaaS implementation " onTopic={onTopic} />);
    expect(h.find).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole("button", { name: "Check trends" }));
    expect(h.find).toHaveBeenCalledWith("SaaS implementation");
    expect(screen.getByText("Interest is rising")).toBeTruthy();
    expect(screen.getByText(/\+100% in the last weeks/)).toBeTruthy();
    expect(screen.getByText("3 of 5 searches left today.")).toBeTruthy();
    await userEvent.click(screen.getByRole("button", { name: "Use as topic: ai implementation agents" }));
    expect(onTopic).toHaveBeenCalledWith("ai implementation agents");
  });
  it("says why when there is no direction, and shows one plain error when the search fails", async () => {
    h.result = found({ direction: null, change_pct: null, rising: [], top: [], note: "Google Trends had too little data on this topic to say whether interest is rising or falling." });
    const first = render(<TrendsBlock item={slot()} topic="x" onTopic={vi.fn()} />);
    await userEvent.click(screen.getByRole("button", { name: "Check trends" }));
    expect(screen.getByText(/too little data/)).toBeTruthy();
    first.unmount();
    h.fail = new Error("no");
    render(<TrendsBlock item={slot()} topic="x" onTopic={vi.fn()} />);
    await userEvent.click(screen.getByRole("button", { name: "Check trends" }));
    expect(screen.getByRole("alert").textContent).toContain("could not be searched");
  });
});
