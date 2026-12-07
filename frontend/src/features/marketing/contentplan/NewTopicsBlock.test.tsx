import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { NewTopicsBlock } from "./NewTopicsBlock";
import type { WebSourcesResult } from "./planApi";
import type { WebSource } from "./researchApi";

const h = vi.hoisted(() => ({ find: vi.fn(), keep: vi.fn(), run: vi.fn(), result: null as WebSourcesResult | null, fail: null as unknown }));
vi.mock("./planApi", () => ({
  useFindWebSources: () => ({ isPending: false, mutate: (topic: string | null, o: { onSuccess: (r: WebSourcesResult) => void; onError: (e: unknown) => void }) => { h.find(topic); if (h.fail) o.onError(h.fail); else if (h.result) o.onSuccess(h.result); } }),
  useKeepWebSources: () => ({ isPending: false, mutate: (kept: string[]) => h.keep(kept) }),
  useRunResearch: () => ({ isPending: false, mutate: (id: string, o: { onSuccess: () => void }) => { h.run(id); o.onSuccess(); } }),
}));

const src = (more: Partial<WebSource> = {}): WebSource => ({ title: "Result 1", url: "https://site1.com/a", summary: "About it.", kind: "google", kept: true, ...more });
const sources = [src(), src({ title: "Rival guide", url: "https://rival.com/g", kind: "competitor", summary: "Rival: their view.", kept: false })];

describe("NewTopicsBlock", () => {
  beforeEach(() => { h.find.mockReset(); h.keep.mockReset(); h.run.mockReset(); h.result = null; h.fail = null; });
  it("searches only when clicked, with the typed topic, and says how many searches are left", async () => {
    h.result = { items: sources, searches: 3, calls_left_today: 47, daily_cap: 50, note: null };
    render(<NewTopicsBlock runId="r1" topic=" AI agents " sources={[]} />);
    expect(h.find).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole("button", { name: "Search the web" }));
    expect(h.find).toHaveBeenCalledWith("AI agents");
    expect(screen.getByText("47 searches left today.")).toBeTruthy();
  });
  it("lists the pages with their kind, and ticking one reports exactly which are kept", async () => {
    render(<NewTopicsBlock runId="r1" topic={null} sources={sources} />);
    expect(screen.getByText("Google result")).toBeTruthy();
    expect(screen.getByText("Competitor")).toBeTruthy();
    expect((screen.getByLabelText("Use: Result 1") as HTMLInputElement).checked).toBe(true);
    await userEvent.click(screen.getByLabelText("Use: Rival guide"));
    expect(h.keep).toHaveBeenLastCalledWith(["https://site1.com/a", "https://rival.com/g"]);
    await userEvent.click(screen.getByLabelText("Use: Result 1"));
    expect(h.keep).toHaveBeenLastCalledWith([]);
  });
  it("step two (Research screen): asks before the paid run, runs it, and shows the suggested topics", async () => {
    render(<NewTopicsBlock runId="r1" topic="x" sources={sources} themes={["Which phase slips most?"]} showRun />);
    expect(screen.getByText("Which phase slips most?")).toBeTruthy();
    await userEvent.click(screen.getByRole("button", { name: "Generate more topics" }));  // topics are already there: the same step now says "generate more"
    expect(h.run).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole("button", { name: "Suggest topics" }));
    expect(h.run).toHaveBeenCalledWith("r1");
  });
  it("on the Research screen a suggested topic can be used as the topic", async () => {
    const onTopic = vi.fn();
    render(<NewTopicsBlock runId="r1" topic="x" sources={sources} themes={["Which phase slips most?"]} showRun onTopic={onTopic} />);
    await userEvent.click(screen.getByRole("button", { name: "Use this topic: Which phase slips most?" }));
    expect(onTopic).toHaveBeenCalledWith("Which phase slips most?");
  });
  it("hides step two on the Plan drawer, is hidden for a started slot, and says why a search is refused", async () => {
    const plan = render(<NewTopicsBlock runId="r1" topic={null} sources={sources} />);
    expect(screen.queryByRole("button", { name: "Suggest topics from these pages" })).toBeNull();
    plan.unmount();
    expect(render(<NewTopicsBlock runId="r1" topic={null} sources={[]} locked />).container.textContent).toBe("");
    h.fail = new Error("x");
    render(<NewTopicsBlock runId="r1" topic={null} sources={[]} />);
    await userEvent.click(screen.getByRole("button", { name: "Search the web" }));
    expect(screen.getByRole("alert").textContent).toContain("could not be searched");
  });
});
