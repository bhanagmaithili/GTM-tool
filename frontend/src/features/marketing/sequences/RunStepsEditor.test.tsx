import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { RunStepsEditor } from "./RunStepsEditor";

const api = vi.hoisted(() => ({ save: vi.fn().mockResolvedValue({}), data: undefined as unknown }));
vi.mock("@/shared/api/generated/content/content", () => ({
  getGetRunStepsQueryKey: (id: string) => ["run-steps", id],
  useGetRunSteps: () => ({ data: api.data }),
  useChangeRunSteps: () => ({ mutateAsync: api.save, isPending: false }),
}));

const STEPS = [
  { id: "a", position: 0, kind: "theme_request", label: null, plain_label: "Choose the theme", enabled: true, done: true },
  { id: "b", position: 1, kind: "agent", label: null, plain_label: "Draft", enabled: true, done: false },
  { id: "c", position: 2, kind: "approve", label: null, plain_label: "Approve", enabled: true, done: false },
];
const show = (canEdit = true) => render(<QueryClientProvider client={new QueryClient()}><RunStepsEditor runId="r1" canEdit={canEdit} /></QueryClientProvider>);

describe("Steps for this period", () => {
  it("shows nothing for a period that has no steps of its own", () => {
    api.data = { run_id: "r1", editable: false, steps: [] };
    show();
    expect(screen.queryByTestId("run-steps-editor")).toBeNull();
  });

  it("moves, switches off and renames a step, then saves the whole list once", async () => {
    api.save.mockClear();
    api.data = { run_id: "r1", editable: true, steps: STEPS };
    show();
    expect(screen.getByRole("button", { name: "Save steps" })).toBeDisabled();
    expect(screen.getByRole("checkbox", { name: "Choose the theme is on" })).toBeDisabled(); // a done step stays on
    await userEvent.click(screen.getByRole("button", { name: "Move Approve up" }));
    await userEvent.click(screen.getByRole("checkbox", { name: "Draft is on" }));
    await userEvent.type(screen.getByLabelText("Name of step 2"), "Sign off");
    await userEvent.click(screen.getByRole("button", { name: "Save steps" }));
    expect(api.save).toHaveBeenCalledTimes(1);
    expect(api.save).toHaveBeenCalledWith({ runId: "r1", data: { steps: [{ id: "a", enabled: true, label: "" }, { id: "c", enabled: true, label: "Sign off" }, { id: "b", enabled: false, label: "" }] } });
  });

  it("a person who may not edit sees the list but cannot change it", () => {
    api.data = { run_id: "r1", editable: true, steps: STEPS };
    show(false);
    expect(screen.queryByRole("button", { name: "Save steps" })).toBeNull();
    expect(screen.getByRole("checkbox", { name: "Draft is on" })).toBeDisabled();
  });
});
