import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { TooltipProvider, toast } from "@/shared/ui";
import { OverdueEscalationCard } from "./OverdueEscalationCard";

const api = vi.hoisted(() => ({ view: null as unknown, save: vi.fn(), setData: vi.fn(), toastOk: vi.fn(), toastErr: vi.fn() }));
vi.mock("@tanstack/react-query", async (load) => ({ ...(await load<object>()), useQueryClient: () => ({ setQueryData: api.setData }) }));
vi.mock("@/shared/api/generated/events/events", () => ({
  useGetEventEscalation: () => ({ data: api.view, isLoading: false, error: null }),
  getGetEventEscalationQueryKey: () => ["/api/v2/events/escalation"],
  saveEventEscalation: api.save,
}));
vi.mock("@/shared/api/generated/team/team", () => ({ useListTeamMembers: () => ({ data: [{ id: "u1", name: "Raghav" }, { id: "u2", name: "Rakesh" }, { id: "u3", name: "John" }] }) }));
vi.spyOn(toast, "success").mockImplementation(api.toastOk as never);
vi.spyOn(toast, "error").mockImplementation(api.toastErr as never);

const view = (fields: object = {}) => ({ alert_enabled: false, owner_after_days: 1, first_after_days: 3, last_after_days: 7, marketing: { first: [], last: [] }, sales: { first: [], last: [] }, ...fields });
const draw = () => render(<TooltipProvider><OverdueEscalationCard /></TooltipProvider>);

beforeEach(() => {
  api.view = view();
  api.save.mockReset().mockImplementation(async (change: object) => ({ ...(api.view as object), ...change }));
  api.setData.mockReset();
});

describe("Settings: Overdue deliverables, who is told", () => {
  it("says in words that the alert is OFF and offers no switch for it", () => {
    draw();
    expect(screen.getByTestId("escalation-state")).toHaveTextContent("The alert is OFF");
    expect(screen.queryByRole("switch")).toBeNull();
    expect(screen.getAllByText(/Nobody is named/)).toHaveLength(4);
  });

  it("says ON when the alert was switched on elsewhere, still without a switch here", () => {
    api.view = view({ alert_enabled: true });
    draw();
    expect(screen.getByTestId("escalation-state")).toHaveTextContent("The alert is ON");
    expect(screen.queryByRole("switch")).toBeNull();
  });

  it("saves the four lists and the days together, and sends nothing about the alert", async () => {
    draw();
    fireEvent.change(screen.getByLabelText("Add someone to Marketing items: first told"), { target: { value: "u1" } });
    fireEvent.change(screen.getByLabelText("Add someone to Marketing items: last told"), { target: { value: "u2" } });
    fireEvent.change(screen.getByLabelText("Add someone to Sales items: first told"), { target: { value: "u3" } });
    fireEvent.change(screen.getByLabelText("Add someone to Sales items: last told"), { target: { value: "u2" } });
    fireEvent.change(screen.getByLabelText("Last step, in days after the due date"), { target: { value: "10" } });
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
    await waitFor(() => expect(api.save).toHaveBeenCalledWith({ owner_after_days: 1, first_after_days: 3, last_after_days: 10, marketing: { first: ["u1"], last: ["u2"] }, sales: { first: ["u3"], last: ["u2"] } }));
    expect(api.save.mock.calls[0][0]).not.toHaveProperty("enabled");
    expect(api.toastOk).toHaveBeenCalled();
  });

  it("removes a person and blocks a save when the days don't run in order", () => {
    api.view = view({ marketing: { first: ["u1"], last: [] } });
    draw();
    fireEvent.click(screen.getByRole("button", { name: "Remove Raghav from Marketing items: first told" }));
    expect(screen.getByRole("button", { name: "Save changes" })).toBeEnabled();
    fireEvent.change(screen.getByLabelText("First step, in days after the due date"), { target: { value: "9" } });
    expect(screen.getByRole("note")).toHaveTextContent("The last step must come after the first");
    expect(screen.getByRole("button", { name: "Save changes" })).toBeDisabled();
    expect(api.save).not.toHaveBeenCalled();
  });

  it("shows a former teammate plainly and a refused save as an error", async () => {
    api.view = view({ sales: { first: ["gone"], last: [] } });
    api.save.mockRejectedValue(new Error("nope"));
    draw();
    expect(screen.getByText(/Former teammate \(no longer on the team\)/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Remove Former teammate (no longer on the team) from Sales items: first told" }));
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
    await waitFor(() => expect(api.toastErr).toHaveBeenCalledWith("That didn't save."));
    expect(screen.getByRole("alert")).toHaveTextContent("Not saved");
  });
});
