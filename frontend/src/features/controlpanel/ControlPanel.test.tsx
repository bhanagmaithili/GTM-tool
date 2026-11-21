import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import { MARKETING_NAV, navFor } from "@/app/shell/nav";
import { MARKETING_HUBS } from "@/app/shell/hubs";
import type { PlanMotionHeader, PlanOverview } from "@/shared/api/generated/model";
import { meCan } from "@/shared/session/can";
import { ConversionBody } from "./ConversionSection";
import { OverviewTab } from "./OverviewTab";
import { VerdictControl } from "./VerdictControl";

const person = (role: string, capabilities: string[] = [], is_admin = false) => ({ role, is_admin, capabilities });
const channel = (name: string, state: string, group: string) => ({
  id: name, motion_key: "be-found", motion_name: "Be found", name, owner: null, owner_note: "Account owner", rhythm: "1 a week", works_in: "review_send", works_in_label: "Review and send (content item)",
  works_in_status: "needs_build", works_in_status_label: "Needs build", approver: null, approver_note: "None", tool: "Framer", measured_by: "Clicks", state, state_label: state, state_reason: null, group,
  result_so_far: null, result_source: null, result_as_of: null, counts: { done: 0, due: 0, overdue: 0 },
});
const data = {
  period_label: "16 Nov to 22 Nov 2026", plan_loaded: true, needs_approval: [], overdue: [], load: [],
  motions: [{ key: "be-found", letter: "A", name: "Be found", purpose: null, goal: null, leads: [], lead_note: "Vinay", verdict: null, verdict_label: null, verdict_reason: null, verdict_set_by: null, verdict_set_at: null, counts: { done: 0, due: 0, overdue: 0 }, headline: null }],
  channels: [channel("Blog articles", "On track", "running"), channel("Reddit", "Parked", "parked")],
} as unknown as PlanOverview;

describe("who sees the Control panel", () => {
  it("is the CEO and whoever is named, never another admin role or a plain marketer", () => {
    expect(meCan(person("ceo", [], true), "marketing_admin")).toBe(true);
    expect(meCan(person("marketing_head", ["marketing_admin"]), "marketing_admin")).toBe(true);
    for (const other of [person("admin", [], true), person("sales_head", [], true), person("superadmin", [], true), person("marketing_head", ["marketing_workspace"]), person("marketing"), person("ae")]) expect(meCan(other, "marketing_admin")).toBe(false);
  });

  it("is one more item in Marketing's menu, listed only with the permission, and absent from the other workspaces", () => {
    const labels = (can: (c: string) => boolean, workspace: "marketing" | "sales" | "partner") => navFor(can, workspace).flatMap((g) => g.items.map((i) => i.label));
    expect(labels(() => true, "marketing")).toContain("Control panel");
    expect(labels((c) => c !== "marketing_admin", "marketing")).not.toContain("Control panel");
    expect(labels(() => true, "sales")).not.toContain("Control panel");
    expect(labels(() => true, "partner")).not.toContain("Control panel");
    expect(MARKETING_NAV.flatMap((g) => g.items).filter((i) => i.capability === "marketing_admin").map((i) => i.label)).toEqual(["Content", "Control panel", "Workflows"]);  // Content (track D) and Workflows (Phase 1) sit behind the same permission
    // Channel review (the monthly review page) is a tab of the Control panel item (X-12), behind the same permission.
    const review = MARKETING_HUBS.find((hub) => hub.key === "control")!.tabs.find((tab) => tab.label === "Channel review")!;
    expect(review).toMatchObject({ to: "/marketing/review", capability: "marketing_admin" });
    expect(labels(() => true, "marketing")).not.toContain("Channel review");
  });
});

describe("Overview", () => {
  it("lists every channel and filters them by state group with counts", async () => {
    render(<QueryClientProvider client={new QueryClient()}><MemoryRouter><OverviewTab data={data} periodText="this week" period="week" /></MemoryRouter></QueryClientProvider>);
    expect(screen.getByRole("button", { name: "All (2)" })).toBeInTheDocument();
    expect(screen.getByText("Blog articles")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Parked or blocked (1)" }));
    expect(screen.queryByText("Blog articles")).not.toBeInTheDocument();
    expect(screen.getByText("Reddit")).toBeInTheDocument();
  });

  it("calls the list of approvals 'Waiting for approval', the My day wording, and never 'Needs approval'", () => {
    render(<QueryClientProvider client={new QueryClient()}><MemoryRouter><OverviewTab data={data} periodText="this week" period="week" /></MemoryRouter></QueryClientProvider>);
    expect(screen.getByText("Waiting for approval (0)")).toBeInTheDocument();
    expect(screen.queryByText(/Needs approval/)).not.toBeInTheDocument();
  });

  it("says so when the plan has not been loaded yet", () => {
    render(<QueryClientProvider client={new QueryClient()}><MemoryRouter><OverviewTab data={{ ...data, plan_loaded: false, motions: [], channels: [] }} periodText="this week" period="week" /></MemoryRouter></QueryClientProvider>);
    expect(screen.getByText("The plan is not loaded yet")).toBeInTheDocument();
  });
});

describe("Verdict", () => {
  const header = { ...data.motions[0], id: "m1", verdict_due: true } as unknown as PlanMotionHeader;

  it("asks for a reason before it saves, and says when the Friday review is due", async () => {
    render(<QueryClientProvider client={new QueryClient()}><VerdictControl header={header} /></QueryClientProvider>);
    expect(screen.getByRole("status")).toHaveTextContent("No verdict yet");
    await userEvent.click(screen.getByRole("button", { name: "Set verdict" }));
    expect(screen.getByRole("radio", { name: "Too early to call" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("radio", { name: "Working" }));
    await userEvent.click(screen.getByRole("button", { name: "Save verdict" }));
    expect(screen.getByText("Pick a verdict and say why.")).toBeInTheDocument();
  });
});

vi.mock("@/shared/api/generated/marketing-control-panel/marketing-control-panel", async (original) => ({
  ...(await original<object>()),
  useControlUnassigned: () => ({ data: [] }),
  useControlFridaySummary: () => ({ isPending: false, isError: false, data: { period_label: "9 Nov to 15 Nov 2026", motions: [] } }),
  useControlConversion: () => ({
    isPending: false, isError: false, refetch: () => undefined,
    data: {
      period_label: "9 Nov to 15 Nov 2026", unmapped: 1,
      sources: [
        { id: "s1", source: "LinkedIn lead forms", capture_method: "Imported by list", reaches_crm: "partly", attribution_key: "utm_source=linkedin", note: null, leads: 12 },
        { id: "s2", source: "Newsletter", capture_method: null, reaches_crm: "no", attribution_key: null, note: "No send since 9 Sep", leads: null },
      ],
      funnel: [{ label: "Leads", count: 12, note: null }, { label: "In the CRM", count: 4, note: null }, { label: "Meetings", count: null, note: "Waiting for data." }],
    },
  }),
}));

describe("Conversion", () => {
  it("counts mapped sources, says 'Not counted yet' for the rest and gives the funnel; Add lead source only while editing", () => {
    const { rerender } = render(<QueryClientProvider client={new QueryClient()}><ConversionBody motionKey="be-found" period="week" editing={false} /></QueryClientProvider>);
    expect(screen.getAllByText("12")).toHaveLength(2); // the source row and the first funnel step
    expect(screen.getByText("Not counted yet")).toBeInTheDocument();
    expect(screen.getByText(/1 of 2 sources have no lead field mapped/)).toBeInTheDocument();
    expect(screen.getByText("Funnel, 9 Nov to 15 Nov 2026")).toBeInTheDocument();
    expect(screen.getByText("Waiting for data.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Add lead source" })).toBeNull();
    rerender(<QueryClientProvider client={new QueryClient()}><ConversionBody motionKey="be-found" period="week" editing /></QueryClientProvider>);
    expect(screen.getByRole("button", { name: "Add lead source" })).toBeInTheDocument();
  });
});
