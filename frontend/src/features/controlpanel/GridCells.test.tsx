import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";

import type { PlanChannelRow } from "@/shared/api/generated/model";
import { ChannelsTable } from "./ChannelsSection";
import { NoChannelNote } from "./GridCells";

const base = { id: "c1", name: "Pillar pages", motion_key: "be-found", motion_name: "Be found", group: "running", counts: {}, approver: null, approver_note: null, owner: { id: "u1", name: "Harika" }, owner_note: null, state: "on_track", state_label: "On track", state_reason: null, works_in: "content_sequence", works_in_label: "Content sequence", works_in_status: "exists", works_in_status_label: "Exists", tool: "Framer", measured_by: "Clicks per page", result_so_far: null, result_source: null, result_as_of: null, target_label: null, rhythm: null };
const show = (live: Record<string, unknown> | undefined) => render(<MemoryRouter><ChannelsTable rows={[{ ...base, live } as unknown as PlanChannelRow]} group="all" period="30 days" /></MemoryRouter>);

describe("the grid reads from the live records", () => {
  it("shows the live owner, output, works-in rows, tool, measured by, result and state, with the plan's words beside them when they differ", () => {
    show({
      owner: { id: "u2", name: "Vinay" }, owner_source: "owner of the content sequence 'Blog run'", owner_records: "Harika (owner of the content sequence 'Blog run')", output_text: "1 piece posted",
      works_in_status: "partly", works_in_status_label: "Partly built", works_in_why: "Built, but nothing of this channel is in it yet.",
      tool: { text: "Framer: no connection in the CRM, numbers come by hand or import" }, measured_by: { text: "Google sync: per-page numbers for 3 pages", as_of: "2026-11-15T00:00:00Z" },
      result: { text: "420 non-brand clicks across 3 pages", source: "Search Console via the Google sync", as_of: "2026-11-15T00:00:00Z" },
      state: "stalled", state_label: "Stalled", state_reason: "An approved content sequence, but nothing made or done in 30 days.", state_recorded_label: "On track",
    });
    const text = document.body.textContent ?? "";
    expect(text).toContain("Vinay");
    expect(text).toContain("Records: Harika");
    expect(text).toContain("Made: 1 piece posted");
    expect(text).toContain("Partly built");
    expect(text).toContain("nothing of this channel is in it yet");
    expect(text).toContain("Framer: no connection in the CRM");
    expect(text).toContain("Plan says: Clicks per page");
    expect(text).toContain("420 non-brand clicks across 3 pages");
    expect(screen.getByText("Stalled")).toBeTruthy();
    expect(text).toContain("Plan says: On track");
  });

  it("says what is missing instead of a bare dash, and keeps a person's decision with the facts beside it", () => {
    show({ result: { missing: "Nothing is bound: no number entered." }, measured_by: { missing: "Nothing is bound: no number entered." }, tool: { missing: "No tool is named." },
           state: "blocked", state_label: "Blocked", state_reason: "Client numbers", state_final: true, facts_state_label: "On track: 1 piece posted this period." });
    const text = document.body.textContent ?? "";
    expect(text).toContain("Nothing is bound: no number entered.");
    expect(text).toContain("Tool: nothing bound yet.");  // the short line; the reason sits behind it
    expect(text).toContain("Blocked");
    expect(text).toContain("Facts show: On track: 1 piece posted this period.");
  });

  it("still renders a row the server sent without the live block", () => {
    show(undefined);
    expect(screen.getByText("On track")).toBeTruthy();
    expect(document.body.textContent).toContain("Framer");
  });
});

describe("tasks under no channel", () => {
  it("says how many open tasks are in no row, and says nothing when there are none", () => {
    const { container, rerender } = render(<NoChannelNote count={69} />);
    expect(container.textContent).toContain("69 open tasks sit under no channel");
    rerender(<NoChannelNote count={0} />);
    expect(container.textContent).toBe("");
  });
});

describe("rhythm words without a target", () => {
  it("shows the words as 'Plan says' in the row and counts how many channels still need a target", async () => {
    const { RhythmNote } = await import("./GridCells");
    render(<MemoryRouter><ChannelsTable rows={[{ ...base, rhythm: "1 a Week", live: {} } as unknown as PlanChannelRow]} group="all" period="30 days" /></MemoryRouter>);
    expect(document.body.textContent).toContain("Plan says: 1 a Week");  // the row of a channel with rhythm words and no target
    const rows = [{ rhythm: "Monthly", target_label: null }, { rhythm: "1 a week", target_label: "1 per week" }, { rhythm: null, target_label: null }, { rhythm: "Daily scout", target_label: null }] as unknown as PlanChannelRow[];
    const { container } = render(<RhythmNote rows={rows} />);
    expect(container.textContent).toContain("2 channels have rhythm words but no target yet");
    expect(render(<RhythmNote rows={[]} />).container.textContent).toBe("");
  });
});
