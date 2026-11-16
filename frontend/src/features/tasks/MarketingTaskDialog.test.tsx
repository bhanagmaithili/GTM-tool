import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import { MarketingTaskDialog } from "./MarketingTaskDialog";

const mutateAsync = vi.fn().mockResolvedValue({});
let programs: { value: string; label: string }[] = [];
vi.mock("@/shared/api/generated/tasks/tasks", () => ({
  useListPrograms: () => ({ data: programs }),
  useCreateMarketingTask: () => ({ mutateAsync, isPending: false }),
}));
vi.mock("./useTaskActions", () => ({ useRefreshTasks: () => vi.fn() }));
vi.mock("./RecordPicker", () => ({ RecordPicker: () => <div>account picker</div> }));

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
    expect(screen.queryByText("Program (optional)")).not.toBeInTheDocument();
    await userEvent.type(screen.getByPlaceholderText(/Encore artwork/), "Send the Encore artwork");
    await userEvent.click(screen.getByRole("button", { name: "Add task" }));
    expect(mutateAsync).toHaveBeenCalledWith({ data: expect.objectContaining({ title: "Send the Encore artwork", assigned_to_id: "me" }) });
    expect(mutateAsync.mock.calls[0][0].data).not.toHaveProperty("link_id");
  });

  it("offers the program list once it has options", () => {
    programs = [{ value: "abm", label: "ABM" }];
    show();
    expect(screen.getByText("Program (optional)")).toBeInTheDocument();
  });
});
