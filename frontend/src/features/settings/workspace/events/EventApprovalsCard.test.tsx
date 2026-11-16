import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { TooltipProvider } from "@/shared/ui";
import { EventApprovalsCard } from "./EventApprovalsCard";

const api = vi.hoisted(() => ({
  config: null as unknown,
  save: vi.fn(),
  setData: vi.fn(),
}));
vi.mock("@tanstack/react-query", async (load) => ({ ...(await load<object>()), useQueryClient: () => ({ setQueryData: api.setData }) }));
vi.mock("@/shared/api/generated/events/events", () => ({
  useGetEventConfig: () => ({ data: api.config, isLoading: false, error: null }),
  getGetEventConfigQueryKey: () => ["/api/v2/events/config"],
  saveEventConfig: api.save,
}));
vi.mock("@/shared/api/generated/team/team", () => ({ useListTeamMembers: () => ({ data: [{ id: "u1", name: "Raghav" }, { id: "u2", name: "Rakesh" }] }) }));

const config = (fields: object = {}) => ({ approval_chain: {}, approval_mode: {}, tasks_enabled: false, approval_email_enabled: false, approval_email_cc: [], approval_email_reply_capture_enabled: false, ...fields });

beforeEach(() => {
  api.config = config();
  api.save.mockReset().mockImplementation(async (change: object) => ({ ...(api.config as object), ...change }));
  api.setData.mockReset();
});

describe("Settings: Event approvals", () => {
  it("shows the email switch OFF by default with the plain words", () => {
    render(<TooltipProvider><EventApprovalsCard /></TooltipProvider>);
    expect(screen.getByRole("switch", { name: "Off" })).toHaveAttribute("aria-checked", "false");
    expect(screen.getByText("Nothing is emailed while this is off.")).toBeInTheDocument();
    expect(api.save).not.toHaveBeenCalled();
  });

  it("asks before turning emails on, and does nothing if the answer is cancel", async () => {
    render(<TooltipProvider><EventApprovalsCard /></TooltipProvider>);
    fireEvent.click(screen.getByRole("switch", { name: "Off" }));
    expect(api.save).not.toHaveBeenCalled();
    expect(await screen.findByText(/Emails to approvers will start: continue\?/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(api.save).not.toHaveBeenCalled();
  });

  it("turns emails on only after the confirmation, through the event config call", async () => {
    render(<TooltipProvider><EventApprovalsCard /></TooltipProvider>);
    fireEvent.click(screen.getByRole("switch", { name: "Off" }));
    fireEvent.click(await screen.findByRole("button", { name: "Yes, turn emails on" }));
    await waitFor(() => expect(api.save).toHaveBeenCalledWith({ approval_email_enabled: true }));
  });

  it("shows the reply capture switch OFF by default and asks before turning it on", async () => {
    render(<TooltipProvider><EventApprovalsCard /></TooltipProvider>);
    expect(screen.getByRole("switch", { name: "Replies as notes off" })).toHaveAttribute("aria-checked", "false");
    expect(screen.getByText(/replies to approval emails are not read/i)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("switch", { name: "Replies as notes off" }));
    expect(api.save).not.toHaveBeenCalled();
    expect(await screen.findByText(/start reading replies to approval emails/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(api.save).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("switch", { name: "Replies as notes off" }));
    fireEvent.click(await screen.findByRole("button", { name: "Yes, add replies as notes" }));
    await waitFor(() => expect(api.save).toHaveBeenCalledWith({ approval_email_reply_capture_enabled: true }));
  });

  it("turns reply capture off without asking and says it does nothing while emails are off", async () => {
    api.config = config({ approval_email_reply_capture_enabled: true });
    render(<TooltipProvider><EventApprovalsCard /></TooltipProvider>);
    expect(screen.getByText(/It does nothing while approval emails are off/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("switch", { name: "Replies as notes on" }));
    await waitFor(() => expect(api.save).toHaveBeenCalledWith({ approval_email_reply_capture_enabled: false }));
  });

  it("turns emails off without asking", async () => {
    api.config = config({ approval_email_enabled: true });
    render(<TooltipProvider><EventApprovalsCard /></TooltipProvider>);
    fireEvent.click(screen.getByRole("switch", { name: "On" }));
    await waitFor(() => expect(api.save).toHaveBeenCalledWith({ approval_email_enabled: false }));
  });

  it("saves the order, the mode and who is copied together", async () => {
    render(<TooltipProvider><EventApprovalsCard /></TooltipProvider>);
    const expense = document.querySelector('[data-kind="expense"]') as HTMLElement;
    fireEvent.change(within(expense).getByLabelText(/Add an approver to/), { target: { value: "u:u1" } });
    fireEvent.change(within(expense).getByLabelText(/Add an approver to/), { target: { value: "u:u2" } });
    fireEvent.change(within(expense).getByLabelText(/Add an approver to/), { target: { value: "r:admin" } });
    fireEvent.click(within(expense).getByRole("button", { name: "Move Rakesh up" }));
    fireEvent.click(within(expense).getByRole("radio", { name: "All, any order" }));
    fireEvent.click(await screen.findByRole("button", { name: "Save changes" }));
    await waitFor(() => expect(api.save).toHaveBeenCalled());
    const sent = api.save.mock.calls[0][0] as { approval_chain: Record<string, unknown>; approval_mode: Record<string, string>; approval_email_enabled?: boolean };
    expect(sent.approval_chain.expense).toEqual([{ user_id: "u2" }, { user_id: "u1" }, { role: "admin" }]);
    expect(sent.approval_mode).toEqual({ expense: "all" });
    expect("approval_email_enabled" in sent).toBe(false); // saving the order never flips the switch
  });
});
