import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { describe, expect, it, vi } from "vitest";

import type { PlanChannelRow, PlanExperiment } from "@/shared/api/generated/model";
import { ExperimentDialog } from "./ExperimentDialog";
import { ExperimentsSection } from "./ExperimentsSection";

const api = vi.hoisted(() => ({ list: vi.fn(), add: vi.fn(), change: vi.fn() }));
vi.mock("@/shared/api/generated/marketing-control-panel/marketing-control-panel", () => ({
  useControlExperiments: () => api.list(),
  useControlAddExperiment: () => ({ mutate: api.add, isPending: false }),
  useControlChangeExperiment: () => ({ mutate: api.change, isPending: false }),
  useControlAuditTrail: () => ({ isPending: false, data: [] }),
}));
vi.mock("@/shared/api/generated/team/team", () => ({ useListTeamMembers: () => ({ data: [{ id: "u1", name: "Harika" }] }) }));

const exp = { id: "e1", motion_key: "be-found", channel_id: null, channel: "Blog articles", hypothesis: "Shorter titles lift clicks", change: "6 word titles", starts_on: "2026-11-17", ends_on: "2026-12-01", metric: "Blog CTR", result: null, decision: null, owner: { id: "u1", name: "Harika" }, status: "running" } as unknown as PlanExperiment;
const withGroups = { ...exp, name: "Comparison vs category pages", crm_measure: "leads_by_landing_page", groups: [{ label: "Comparison pages", pattern: "/compare/*" }, { label: "Category pages", pattern: "/category/*" }], crm_value: [{ label: "Comparison pages", leads: 12 }, { label: "Category pages", leads: 1 }] };
const wrap = (node: React.ReactNode) => render(<QueryClientProvider client={new QueryClient()}>{node}</QueryClientProvider>);

describe("Experiments", () => {
  it("lists each experiment and offers Add and Edit only while editing the plan", () => {
    api.list.mockReturnValue({ isPending: false, isError: false, data: [exp] });
    const { rerender } = wrap(<ExperimentsSection motionKey="be-found" channels={[]} editing={false} />);
    expect(screen.getByText("Shorter titles lift clicks")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Add experiment" })).not.toBeInTheDocument();
    rerender(<QueryClientProvider client={new QueryClient()}><ExperimentsSection motionKey="be-found" channels={[]} editing /></QueryClientProvider>);
    expect(screen.getByRole("button", { name: "Add experiment" })).toBeInTheDocument();
  });

  it("says so when there are none", () => {
    api.list.mockReturnValue({ isPending: false, isError: false, data: [] });
    wrap(<ExperimentsSection motionKey="be-found" channels={[]} editing={false} />);
    expect(screen.getByText(/No experiments yet/)).toBeInTheDocument();
  });

  it("needs a hypothesis to add, and a result before a decision", async () => {
    wrap(<ExperimentDialog motionKey="be-found" channels={[] as PlanChannelRow[]} onClose={vi.fn()} />);
    await userEvent.click(screen.getByRole("button", { name: "Save experiment" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("needs a hypothesis");
    expect(api.add).not.toHaveBeenCalled();
    await userEvent.type(screen.getByLabelText("Hypothesis"), "Shorter titles");
    await userEvent.click(screen.getByRole("button", { name: "Save experiment" }));
    await waitFor(() => expect(api.add).toHaveBeenCalledWith({ key: "be-found", data: expect.objectContaining({ hypothesis: "Shorter titles", channel_id: null }) }, expect.anything()));
  });

  it("will not decide without a result", async () => {
    wrap(<ExperimentDialog motionKey="be-found" channels={[]} experiment={exp} onClose={vi.fn()} />);
    await userEvent.selectOptions(screen.getByLabelText("Decision"), "adopt");
    await userEvent.click(screen.getByRole("button", { name: "Save experiment" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("result before deciding");
    expect(api.change).not.toHaveBeenCalled();
  });

  it("shows the name, each group and the leads it brought in, and says No source yet when the measure cannot be counted", () => {
    api.list.mockReturnValue({ isPending: false, isError: false, data: [withGroups] });
    const { rerender } = wrap(<ExperimentsSection motionKey="be-found" channels={[]} editing={false} />);
    expect(screen.getByText("Comparison vs category pages")).toBeInTheDocument();
    expect(screen.getByText("Comparison pages: 12 leads, Category pages: 1 lead")).toBeInTheDocument();
    api.list.mockReturnValue({ isPending: false, isError: false, data: [{ ...withGroups, crm_value: null }] });
    rerender(<QueryClientProvider client={new QueryClient()}><ExperimentsSection motionKey="be-found" channels={[]} editing={false} /></QueryClientProvider>);
    expect(screen.getByText("Measured by the CRM: No source yet")).toBeInTheDocument();
  });

  it("refuses a group whose page path does not start with /", async () => {
    api.add.mockClear();  // an earlier test in this file saved an experiment through the same mock
    wrap(<ExperimentDialog motionKey="be-found" channels={[]} onClose={vi.fn()} />);
    await userEvent.type(screen.getByLabelText("Hypothesis"), "Comparison pages bring more demos");
    await userEvent.click(screen.getByRole("button", { name: "Add a group" }));
    await userEvent.type(screen.getByLabelText("Group 1 label"), "Comparison pages");
    await userEvent.type(screen.getByLabelText("Group 1 page path"), "compare");
    await userEvent.click(screen.getByRole("button", { name: "Save experiment" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("starts with /");
    expect(api.add).not.toHaveBeenCalled();
  });
});
