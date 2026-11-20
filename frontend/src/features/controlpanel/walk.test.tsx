import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { describe, expect, it, vi } from "vitest";

import { MARKETING_HUBS, tabActive, tabsHere } from "@/app/shell/hubs";
import type { PlanChannelRow, PlanItemRow, PlanOverview } from "@/shared/api/generated/model";
import { ChannelsTable } from "./ChannelsSection";
import { OverviewTab } from "./OverviewTab";
import { isStale } from "./stale";

vi.mock("./FridaySummary", () => ({ FridaySummary: () => null }));
vi.mock("./UnassignedQueue", () => ({ UnassignedQueue: () => null }));

describe("stale numbers", () => {
  const today = new Date("2026-11-20T10:00:00");  // a Friday: the last complete week is 9 to 15 Nov
  it("calls a number stale only when its period ended before the last complete week", () => {
    expect(isStale("2026-11-15", today)).toBe(false);  // the Sunday that ended last week: current
    expect(isStale("2026-11-09", today)).toBe(true);   // the week before that
    expect(isStale("2026-11-19T06:00:00Z", today)).toBe(false);
    expect(isStale(null, today)).toBe(false);
  });
});

describe("Measured by and Result with nothing bound", () => {
  it("say one short line each and keep the long reasons behind a disclosure, so the row stays small", () => {
    const row = { id: "c1", name: "Creators", motion_key: "be-there", motion_name: "Be there", group: "planned", counts: {}, approver: null, approver_note: null, owner: null, state: "planned", state_label: "Planned", tool: null, measured_by: null, result_so_far: null,
      live: { measured_by: { missing: "No number exists in the CRM for this: none entered, no site-level number, no synced pages, no tool sync, and the CRM keeps no count of its own for it." }, result: { missing: "No number exists in the CRM for this: none entered, no site-level number, no synced pages, no tool sync, and the CRM keeps no count of its own for it." } } } as unknown as PlanChannelRow;
    render(<MemoryRouter><ChannelsTable rows={[row]} group="all" period="30 days" /></MemoryRouter>);
    expect(screen.getByText("No number yet. Enter one in Edit tiles and numbers.")).toBeTruthy();
    expect(screen.getByText("Measured by: nothing bound yet.")).toBeTruthy();
    expect(document.querySelectorAll("details").length).toBeGreaterThanOrEqual(2);
  });
});

describe("the Overview's long Overdue list", () => {
  const item = (n: number, owner: string, channel: string) => ({ id: `i${n}`, title: `Task ${n}`, motion_name: "Be found", channel, owner: { id: owner, name: owner }, due_at: "2026-11-01T09:00:00Z", status: "todo", status_label: "To do", overdue: true } as unknown as PlanItemRow);
  const data = (overdue: PlanItemRow[]) => ({ period_label: "p", plan_loaded: true, needs_approval: [], overdue, load: [], motions: [], channels: [], tasks_no_channel: 0 }) as unknown as PlanOverview;
  it("is grouped by owner with what each owner is holding up", () => {
    const items = [...Array.from({ length: 6 }, (_, n) => item(n, "Harika", "Blog articles")), ...Array.from({ length: 4 }, (_, n) => item(10 + n, "Vinay", "Technical SEO")), item(20, "Raghav", "Pillar pages"), item(21, "Raghav", "Pillar pages")];
    render(<QueryClientProvider client={new QueryClient()}><MemoryRouter><OverviewTab data={data(items)} periodText="this week" period="week" /></MemoryRouter></QueryClientProvider>);
    expect(screen.getByText(/Harika \(6\)/)).toBeTruthy();
    expect(document.body.textContent).toContain("holding up Blog articles");
    expect(document.body.textContent).toContain("Overdue (12)");
  });
});

describe("the Plan hub", () => {
  it("lights the Backlog tab, and only that tab, on the Backlog page", () => {
    const plan = MARKETING_HUBS.find((h) => h.key === "plan")!;
    const shown = tabsHere(plan);
    const lit = shown.filter((tab) => tabActive(tab, "/marketing/backlog", "", shown)).map((tab) => tab.label);
    expect(lit).toEqual(["Backlog"]);
  });
});
