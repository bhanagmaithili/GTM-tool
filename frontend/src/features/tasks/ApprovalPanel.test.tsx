import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ApprovalPanel } from "./ApprovalPanel";

const approve = vi.fn().mockResolvedValue({});
const sendBack = vi.fn().mockResolvedValue({});
let queues: Record<string, unknown[]> = {};
vi.mock("@/shared/api/generated/tasks/tasks", () => ({
  useGetTaskQueue: (params: { scope: string }) => ({ data: { items: queues[params.scope] ?? [] } }),
  useApproveMarketingTask: () => ({ mutateAsync: approve, isPending: false }),
  useSendMarketingTaskBack: () => ({ mutateAsync: sendBack, isPending: false }),
}));
vi.mock("./useTaskActions", () => ({ useRefreshTasks: () => vi.fn() }));

const task = (id: string, title: string) => ({ id, title, status: "needs_approval", program: "Be found", channel: "Blog articles", done_when: "Live", assignee: { name: "Harika" }, approver: { name: "Raghav" } });

describe("ApprovalPanel", () => {
  beforeEach(() => {
    approve.mockClear();
    sendBack.mockClear();
  });

  it("shows nothing when nothing is waiting", () => {
    queues = {};
    const { container } = render(<ApprovalPanel onOpen={vi.fn()} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("lets the approver approve, or send back with a reason", async () => {
    queues = { approving: [task("a", "Publish the payroll page"), task("b", "Post the case study")] };
    render(<ApprovalPanel onOpen={vi.fn()} />);
    expect(screen.getByText("Waiting for your approval · 2")).toBeInTheDocument();
    await userEvent.click(screen.getAllByRole("button", { name: "Approve" })[0]);
    expect(approve).toHaveBeenCalledWith({ taskId: "a" });
    await userEvent.click(screen.getAllByRole("button", { name: "Send back" })[1]);
    const send = screen.getAllByRole("button", { name: "Send back" })[1]; // task a's own button comes first, then the open form's
    expect(send).toBeDisabled(); // a reason is required
    await userEvent.type(screen.getByLabelText("What needs changing"), "Wrong logo");
    await userEvent.click(send);
    expect(sendBack).toHaveBeenCalledWith({ taskId: "b", data: { note: "Wrong logo" } });
  });

  it("shows the owner their own waiting task without approve buttons", () => {
    queues = { mine: [task("c", "Update the newsletter")] };
    render(<ApprovalPanel onOpen={vi.fn()} />);
    expect(screen.getByText("Waiting for Raghav", { exact: false })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Approve" })).not.toBeInTheDocument();
  });
});
