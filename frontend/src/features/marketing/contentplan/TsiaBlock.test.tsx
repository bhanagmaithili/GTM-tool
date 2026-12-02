import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { SlotItem } from "./planApi";
import type { TsiaView } from "./researchToolsApi";
import { TsiaBlock } from "./TsiaBlock";

const h = vi.hoisted(() => ({ run: vi.fn(), keep: vi.fn(), view: null as TsiaView | null, fail: null as unknown }));
vi.mock("./researchToolsApi", () => ({
  useTsia: () => ({ data: h.view }),
  useRunTsia: () => ({ isPending: false, mutate: (topic: string | null, opts: { onSuccess: () => void; onError: (e: unknown) => void }) => { h.run(topic); if (h.fail) opts.onError(h.fail); else opts.onSuccess(); } }),
  useKeepTsia: () => ({ isPending: false, mutate: (kept: string[]) => h.keep(kept) }),
}));

const slot = (more: Partial<SlotItem> = {}) => ({ run_id: "r1", slot_state: "to_plan", project: false, ...more }) as SlotItem;
const view = (more: Partial<TsiaView> = {}): TsiaView => ({
  state: "done", topic: "AI in professional services", note: null, runs_left_today: 4, daily_limit: 5, can_run: true,
  items: [
    { title: "AI in professional services", url: "https://www.tsia.com/a", summary: "Firms pilot AI.", stat: "41% of firms pilot AI", kept: true },
    { title: "Services margins", url: "https://www.tsia.com/b", summary: "Margins fall.", stat: "", kept: true },
  ],
  ideas: ["Why AI scoping beats spreadsheets"], ...more,
});

describe("TsiaBlock", () => {
  beforeEach(() => { h.run.mockReset(); h.keep.mockReset(); h.view = view({ state: "none", items: [], ideas: [] }); h.fail = null; });

  it("needs a topic first, and is hidden for a started slot and a project", () => {
    render(<TsiaBlock item={slot()} topic={null} />);
    expect((screen.getByRole("button", { name: "Run TSIA research" }) as HTMLButtonElement).disabled).toBe(true);
    expect(render(<TsiaBlock item={slot({ slot_state: "triggered" })} topic="x" />).container.textContent).toBe("");
    expect(render(<TsiaBlock item={slot({ project: true })} topic="x" />).container.textContent).toBe("");
  });

  it("asks first, and only then starts one run for the typed topic", async () => {
    render(<TsiaBlock item={slot()} topic=" AI in professional services " />);
    await userEvent.click(screen.getByRole("button", { name: "Run TSIA research" }));
    expect(h.run).not.toHaveBeenCalled();
    expect(screen.getByText(/one paid Studio run of the TSIA agent/)).toBeTruthy();
    await userEvent.click(screen.getByRole("button", { name: "Start TSIA run" }));
    expect(h.run).toHaveBeenCalledWith("AI in professional services");
  });

  it("shows running while the agent works, and cannot be run again meanwhile", () => {
    h.view = view({ state: "running", items: [], ideas: [] });
    render(<TsiaBlock item={slot()} topic="x" />);
    expect(screen.getByRole("status").textContent).toContain("is running");
    expect((screen.getByRole("button", { name: "Running…" }) as HTMLButtonElement).disabled).toBe(true);
  });

  it("lists the findings with their links and statistics, and unticking one keeps the rest", async () => {
    h.view = view();
    render(<TsiaBlock item={slot()} topic="x" />);
    expect(screen.getByRole("link", { name: "AI in professional services" }).getAttribute("href")).toBe("https://www.tsia.com/a");
    expect(screen.getByText("Statistic as TSIA states it: 41% of firms pilot AI")).toBeTruthy();
    expect(screen.getByText("Why AI scoping beats spreadsheets")).toBeTruthy();
    expect(screen.getByText("4 of 5 TSIA runs left today.")).toBeTruthy();
    await userEvent.click(screen.getByRole("checkbox", { name: "Use: AI in professional services" }));
    expect(h.keep).toHaveBeenCalledWith(["https://www.tsia.com/b"]);
  });

  it("says why when a run failed, when it is not switched on, and when starting is refused", async () => {
    h.view = view({ state: "failed", items: [], ideas: [], note: "TSIA research did not give any findings (it found no public tsia.com page for this topic)." });
    const first = render(<TsiaBlock item={slot()} topic="x" />);
    expect(screen.getByRole("alert").textContent).toContain("did not give any findings");
    first.unmount();
    h.view = view({ state: "none", items: [], ideas: [], can_run: false });
    const second = render(<TsiaBlock item={slot()} topic="x" />);
    expect(screen.getByText(/Not switched on yet/)).toBeTruthy();
    expect((screen.getByRole("button", { name: "Run TSIA research" }) as HTMLButtonElement).disabled).toBe(true);
    second.unmount();
    h.view = view({ state: "none", items: [], ideas: [] });
    h.fail = new Error("no");
    render(<TsiaBlock item={slot()} topic="x" />);
    await userEvent.click(screen.getByRole("button", { name: "Run TSIA research" }));
    await userEvent.click(screen.getByRole("button", { name: "Start TSIA run" }));
    expect(screen.getByRole("alert").textContent).toContain("could not be started");
  });
});
