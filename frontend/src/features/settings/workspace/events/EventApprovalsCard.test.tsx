import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { TooltipProvider } from "@/shared/ui";
import { toast } from "@/shared/ui";
import { EventApprovalsCard } from "./EventApprovalsCard";

const api = vi.hoisted(() => ({
  config: null as unknown,
  save: vi.fn(),
  toastOk: vi.fn(),
  toastErr: vi.fn(),
  setData: vi.fn(),
}));
vi.mock("@tanstack/react-query", async (load) => ({ ...(await load<object>()), useQueryClient: () => ({ setQueryData: api.setData }) }));
vi.mock("@/shared/api/generated/events/events", () => ({
  useGetEventConfig: () => ({ data: api.config, isLoading: false, error: null }),
  getGetEventConfigQueryKey: () => ["/api/v2/events/config"],
  saveEventConfig: api.save,
}));
vi.mock("@/shared/api/generated/team/team", () => ({ useListTeamMembers: () => ({ data: [{ id: "u1", name: "Raghav" }, { id: "u2", name: "Rakesh" }] }) }));

vi.spyOn(toast, "success").mockImplementation(api.toastOk as never);
vi.spyOn(toast, "error").mockImplementation(api.toastErr as never);

const config = (fields: object = {}) => ({ approval_chain: {}, approval_mode: {}, tasks_enabled: false, approval_email_enabled: false, approval_email_cc: [], approval_email_reply_capture_enabled: false, ...fields });

beforeEach(() => {
  api.config = config();
  api.save.mockReset().mockImplementation(async (change: object) => ({ ...(api.config as object), ...change }));
  api.setData.mockReset();
});

describe("Settings: Event approvals", () => {
  it("shows the Event tasks switch OFF by default and saves it by itself, with no confirmation", async () => {
    render(<TooltipProvider><EventApprovalsCard /></TooltipProvider>);
    expect(screen.getByTestId("tasks-state")).toHaveTextContent("Tasks are OFF");
    fireEvent.click(screen.getByRole("switch", { name: "Tasks off" }));
    await waitFor(() => expect(api.save).toHaveBeenCalledWith({ tasks_enabled: true }));
    await waitFor(() => expect(api.toastOk).toHaveBeenCalledWith("Event tasks are on."));
  });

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

  it("shows the reply capture switch OFF by default in words, and asks before turning it on", async () => {
    api.config = config({ approval_email_enabled: true });
    render(<TooltipProvider><EventApprovalsCard /></TooltipProvider>);
    expect(screen.getByText("Add replies to approval emails as notes")).toBeInTheDocument();
    expect(screen.getByRole("switch", { name: "Replies as notes off" })).toHaveAttribute("aria-checked", "false");
    expect(screen.getByTestId("replies-state")).toHaveTextContent("Replies are OFF");
    expect(screen.queryByText("Needs the email switch above to be ON first.")).not.toBeInTheDocument();
    expect(screen.getByText("An admin must reconnect the sending mailbox with read access for replies to be captured.")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("switch", { name: "Replies as notes off" }));
    expect(api.save).not.toHaveBeenCalled();
    expect(await screen.findByText(/start reading replies to approval emails/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(api.save).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("switch", { name: "Replies as notes off" }));
    fireEvent.click(await screen.findByRole("button", { name: "Yes, add replies as notes" }));
    await waitFor(() => expect(api.save).toHaveBeenCalledWith({ approval_email_reply_capture_enabled: true }));
  });

  it("refuses to turn replies on while the email switch is off, says why, and sends nothing", () => {
    render(<TooltipProvider><EventApprovalsCard /></TooltipProvider>);
    expect(screen.getByTestId("replies-needs-email")).toHaveTextContent("Needs the email switch above to be ON first.");
    const toggle = screen.getByRole("switch", { name: "Replies as notes off" });
    expect(toggle).not.toBeDisabled();
    fireEvent.click(toggle);
    expect(api.save).not.toHaveBeenCalled();
    expect(api.toastErr).toHaveBeenCalledWith("Needs the email switch above to be ON first.");
    expect(screen.getByRole("alert")).toHaveTextContent("Needs the email switch above to be ON first.");
    expect(screen.queryByRole("button", { name: "Yes, add replies as notes" })).not.toBeInTheDocument();
  });

  it("turns reply capture off without asking", async () => {
    api.config = config({ approval_email_enabled: true, approval_email_reply_capture_enabled: true });
    render(<TooltipProvider><EventApprovalsCard /></TooltipProvider>);
    expect(screen.getByTestId("replies-state")).toHaveTextContent("Replies are ON");
    fireEvent.click(screen.getByRole("switch", { name: "Replies as notes on" }));
    await waitFor(() => expect(api.save).toHaveBeenCalledWith({ approval_email_reply_capture_enabled: false }));
  });

  it("the one Save never carries either switch", async () => {
    api.config = config({ approval_email_enabled: true, approval_email_reply_capture_enabled: true });
    render(<TooltipProvider><EventApprovalsCard /></TooltipProvider>);
    fireEvent.change(screen.getByLabelText("Add someone to copy"), { target: { value: "u1" } });
    fireEvent.click(await screen.findByRole("button", { name: "Save changes" }));
    await waitFor(() => expect(api.save).toHaveBeenCalledTimes(1));
    const sent = api.save.mock.calls[0][0] as object;
    expect("approval_email_enabled" in sent).toBe(false);
    expect("approval_email_reply_capture_enabled" in sent).toBe(false);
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
    fireEvent.change(within(expense).getByLabelText("Small requests (booth, shipping, gifts, travel): how it is answered"), { target: { value: "all" } });
    fireEvent.click(await screen.findByRole("button", { name: "Save changes" }));
    await waitFor(() => expect(api.save).toHaveBeenCalled());
    const sent = api.save.mock.calls[0][0] as { approval_chain: Record<string, unknown>; approval_mode: Record<string, string>; approval_email_enabled?: boolean };
    expect(sent.approval_chain.expense).toEqual([{ user_id: "u2" }, { user_id: "u1" }, { role: "admin" }]);
    expect(sent.approval_mode).toEqual({ expense: "all" });
    expect("approval_email_enabled" in sent).toBe(false); // saving the order never flips the switch
  });

  it("shows the switch state in words, not colour alone", () => {
    const { unmount } = render(<TooltipProvider><EventApprovalsCard /></TooltipProvider>);
    expect(screen.getByTestId("email-state")).toHaveTextContent("Emails are OFF");
    unmount();
    api.config = config({ approval_email_enabled: true });
    render(<TooltipProvider><EventApprovalsCard /></TooltipProvider>);
    expect(screen.getByTestId("email-state")).toHaveTextContent("Emails are ON");
  });

  it("keeps the confirmation readable on a phone and never sends the switch with the order", async () => {
    render(<TooltipProvider><EventApprovalsCard /></TooltipProvider>);
    fireEvent.click(screen.getByRole("switch", { name: "Off" }));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText(/You can turn this off again here at any time/)).toBeInTheDocument();
    expect(dialog.className).toContain("calc(100vw-2rem)");
    fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
    expect(api.save).not.toHaveBeenCalled();
  });

  it("saving the order leaves the email switch OFF even when the stored value is off", async () => {
    render(<TooltipProvider><EventApprovalsCard /></TooltipProvider>);
    const finance = document.querySelector('[data-kind="finance"]') as HTMLElement;
    fireEvent.change(within(finance).getByLabelText(/Add an approver to/), { target: { value: "u:u1" } });
    fireEvent.click(await screen.findByRole("button", { name: "Save changes" }));
    await waitFor(() => expect(api.save).toHaveBeenCalledTimes(1));
    expect(Object.keys(api.save.mock.calls[0][0] as object).sort()).toEqual(["approval_chain", "approval_email_cc", "approval_mode"]);
    await waitFor(() => expect(api.toastOk).toHaveBeenCalledWith("Approval settings saved."));
    expect(screen.getByTestId("email-state")).toHaveTextContent("Emails are OFF");
  });

  it("shows an approver who left the team by a visible name, never blank", () => {
    api.config = config({ approval_chain: { finance: [{ user_id: "u1" }, { user_id: "gone-1" }, { role: "mystery_role" }] } });
    render(<TooltipProvider><EventApprovalsCard /></TooltipProvider>);
    const finance = document.querySelector('[data-kind="finance"]') as HTMLElement;
    expect(within(finance).getByText("Former teammate (no longer on the team)")).toBeInTheDocument();
    expect(within(finance).getByText("Mystery role")).toBeInTheDocument();
    expect(within(finance).getByRole("button", { name: "Remove Former teammate (no longer on the team)" })).toBeInTheDocument();
    expect(within(finance).getByRole("button", { name: "Move Raghav down" })).toBeEnabled();
    expect(within(finance).getByRole("button", { name: "Move Raghav up" })).toBeDisabled();
  });

  it("shows the mode select with its value, and a value that is not on the list", () => {
    api.config = config({ approval_mode: { finance: "all", commercial: "mystery" } });
    render(<TooltipProvider><EventApprovalsCard /></TooltipProvider>);
    const finance = screen.getByLabelText("Finance: how it is answered") as HTMLSelectElement;
    expect(finance.value).toBe("all");
    expect(within(finance).getByRole("option", { name: "All, any order" })).toBeInTheDocument();
    expect(within(finance).getByRole("option", { name: "In order" })).toBeInTheDocument();
    const odd = screen.getByLabelText("Commercial: how it is answered") as HTMLSelectElement;
    expect(odd.value).toBe("mystery");
    expect(odd.selectedOptions[0].textContent).toBe("mystery (treated as In order)");
    expect((screen.getByLabelText("Qualification: how it is answered") as HTMLSelectElement).value).toBe("sequence");
  });

  it("says what happens when nobody is listed, and who is copied when nobody is", () => {
    render(<TooltipProvider><EventApprovalsCard /></TooltipProvider>);
    expect(screen.getAllByText("With no one listed, any admin can decide it, but nobody is asked and nobody is emailed.")).toHaveLength(4);
    expect(screen.getByText("Nobody is copied")).toBeInTheDocument();
  });

  it("lists copied people by name with a remove button named for them, and a former teammate visibly", () => {
    api.config = config({ approval_email_cc: ["u2", "gone-2"] });
    render(<TooltipProvider><EventApprovalsCard /></TooltipProvider>);
    const list = screen.getByTestId("cc-list");
    expect(within(list).getByText("Rakesh")).toBeInTheDocument();
    expect(within(list).getByText("Former teammate (no longer on the team)")).toBeInTheDocument();
    fireEvent.click(within(list).getByRole("button", { name: "Remove Rakesh from the copy list" }));
    expect(within(list).queryByRole("button", { name: "Remove Rakesh from the copy list" })).toBeNull();
    fireEvent.change(within(list).getByLabelText("Add someone to copy"), { target: { value: "u1" } });
    expect(within(list).getByRole("button", { name: "Remove Raghav from the copy list" })).toBeInTheDocument();
  });

  it("uses a full-width column with wrapping names and large buttons for narrow screens", () => {
    api.config = config({ approval_chain: { finance: [{ user_id: "u1" }] } });
    render(<TooltipProvider><EventApprovalsCard /></TooltipProvider>);
    const finance = document.querySelector('[data-kind="finance"]') as HTMLElement;
    expect(within(finance).getByText("Raghav").parentElement).toHaveClass("break-words", "min-w-0");
    expect(within(finance).getByRole("button", { name: "Remove Raghav" })).toHaveClass("size-9");
    expect(screen.getByLabelText("Finance: how it is answered")).toHaveClass("w-full");
  });

  it("shows the API error on the card and in a toast when saving fails, and keeps the edits", async () => {
    api.save.mockRejectedValueOnce(new Error("boom"));
    render(<TooltipProvider><EventApprovalsCard /></TooltipProvider>);
    const finance = document.querySelector('[data-kind="finance"]') as HTMLElement;
    fireEvent.change(within(finance).getByLabelText(/Add an approver to/), { target: { value: "u:u1" } });
    fireEvent.click(await screen.findByRole("button", { name: "Save changes" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Not saved: That didn't save.");
    expect(api.toastErr).toHaveBeenCalledWith("That didn't save.");
    expect(within(finance).getByText("Raghav")).toBeInTheDocument();
  });
});
