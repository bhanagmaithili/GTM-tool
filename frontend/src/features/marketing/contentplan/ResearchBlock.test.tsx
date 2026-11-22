import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ResearchBlock } from "./ResearchBlock";
import type { SlotItem } from "./planApi";

const h = vi.hoisted(() => ({ mutate: vi.fn() }));
vi.mock("./planApi", () => ({ useRunResearch: () => ({ mutate: h.mutate, isPending: false }) }));

const item = (more: Partial<SlotItem> = {}) => ({ run_id: "r1", slot_state: "to_plan", research_status: "done", research_themes: ["Why do implementations run late?", "Which phase slips most?"], research_sources: [{ title: "Beacon home", url: "https://beacon.li", why: "Only source supplied." }], ...more }) as SlotItem;
const wrap = (i: SlotItem, onTopic = vi.fn()) => render(<QueryClientProvider client={new QueryClient()}><ResearchBlock item={i} onTopic={onTopic} /></QueryClientProvider>);

describe("ResearchBlock", () => {
  beforeEach(() => h.mutate.mockReset());
  it("shows the themes and fills the topic with one click", async () => {
    const onTopic = vi.fn();
    wrap(item(), onTopic);
    await userEvent.click(screen.getByRole("button", { name: "Which phase slips most?" }));
    expect(onTopic).toHaveBeenCalledWith("Which phase slips most?");
    expect(screen.getByText("Beacon home")).toBeTruthy();
  });
  it("asks first, then starts one run", async () => {
    wrap(item({ research_status: "none", research_themes: [] }));
    await userEvent.click(screen.getByRole("button", { name: "Run research now" }));
    expect(h.mutate).not.toHaveBeenCalled();
    expect(screen.getByText(/one paid Studio run/)).toBeTruthy();
    await userEvent.click(screen.getByRole("button", { name: "Run research" }));
    expect(h.mutate.mock.calls[0][0]).toBe("r1");
  });
  it("says why a run did not finish and is hidden for a started slot", () => {
    const failed = wrap(item({ research_status: "failed", research_note: "Research did not finish: input too large." }));
    expect(screen.getByRole("alert").textContent).toContain("did not finish");
    failed.unmount();
    wrap(item({ slot_state: "triggered" }));
    expect(screen.queryByRole("region", { name: "Research" })).toBeNull();
  });
});
