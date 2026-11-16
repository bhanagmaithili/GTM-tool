import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import { MarketingTaskDialog } from "./MarketingTaskDialog";

const mutateAsync = vi.fn().mockResolvedValue({});
let programs: { value: string; label: string; channels?: string[] }[] = [];
vi.mock("@/shared/api/generated/tasks/tasks", () => ({
  useListPrograms: () => ({ data: programs }),
  useGetApprovalSettings: () => ({ data: { default_approver: { id: "me", name: "Abhinav" }, chosen: false } }),
  useCreateMarketingTask: () => ({ mutateAsync, isPending: false }),
}));
vi.mock("./useTaskActions", () => ({ useRefreshTasks: () => vi.fn() }));
vi.mock("./RecordPicker", () => ({
  RecordPicker: ({ onChange, types }: { onChange: (r: unknown) => void; types: string[] }) => (
    <button type="button" onClick={() => onChange({ type: "event", id: "ev1", name: "Dreamforce" })}>
      picker {types.join("+")}
    </button>
  ),
}));

const show = () =>
  render(
    <MemoryRouter>
      <MarketingTaskDialog onClose={vi.fn()} meId="me" team={[{ id: "me", name: "Abhinav" } as never]} />
    </MemoryRouter>,
  );

describe("MarketingTaskDialog", () => {
  it("makes a task that is about nothing, with no program list until an admin sets one up", async () => {
    programs = [];
    show();
    expect(screen.getByLabelText("Program (optional)")).toBeDisabled(); // shown, but nothing to pick yet
    expect(screen.getByLabelText("Channel (optional)")).toBeDisabled();
    expect(screen.getByText(/No programs yet: an admin adds them in Settings/)).toBeInTheDocument();
    await userEvent.type(screen.getByPlaceholderText(/Encore artwork/), "Send the Encore artwork");
    await userEvent.click(screen.getByRole("button", { name: "Add task" }));
    expect(mutateAsync).toHaveBeenCalledWith({ data: expect.objectContaining({ title: "Send the Encore artwork", assigned_to_id: "me" }) });
    expect(mutateAsync.mock.calls[0][0].data).not.toHaveProperty("link_id");
    expect(mutateAsync.mock.calls[0][0].data.approver_id).toBe("me"); // the default approver is filled in until the person picks another
  });

  it("offers the program list once it has options", () => {
    programs = [{ value: "abm", label: "ABM" }];
    show();
    expect(screen.getByLabelText("Program (optional)")).toBeEnabled();
  });

  it("offers a program's channels, the approver, done-when and repeat, and sends them", async () => {
    mutateAsync.mockClear();
    programs = [{ value: "Be found", label: "Be found", channels: ["Blog articles", "Pillar pages"] }];
    show();
    await userEvent.type(screen.getByPlaceholderText(/Encore artwork/), "Publish the payroll pillar page");
    expect(screen.getByLabelText("Channel (optional)")).toBeDisabled(); // none until a program is picked
    await userEvent.selectOptions(screen.getByLabelText("Program (optional)"), "Be found");
    await userEvent.selectOptions(screen.getByLabelText("Channel (optional)"), "Pillar pages");
    await userEvent.selectOptions(screen.getByLabelText("Approved by (optional)"), "me");
    await userEvent.selectOptions(screen.getByLabelText("Repeats"), "monthly");
    await userEvent.type(screen.getByPlaceholderText(/live and indexed/), "Page live");
    await userEvent.click(screen.getByRole("button", { name: "Add task" }));
    expect(mutateAsync).toHaveBeenCalledWith({
      data: expect.objectContaining({ program: "Be found", channel: "Pillar pages", approver_id: "me", recurrence: "monthly", done_when: "Page live" }),
    });
  });

  it("can be about an event as well as an account", async () => {
    mutateAsync.mockClear();
    programs = [];
    show();
    expect(screen.getByRole("button", { name: "picker event+company" })).toBeInTheDocument();
    await userEvent.type(screen.getByPlaceholderText(/Encore artwork/), "Book the Dreamforce booth");
    await userEvent.click(screen.getByRole("button", { name: "picker event+company" }));
    await userEvent.click(screen.getByRole("button", { name: "Add task" }));
    expect(mutateAsync).toHaveBeenCalledWith({ data: expect.objectContaining({ link_type: "event", link_id: "ev1" }) });
  });
});
