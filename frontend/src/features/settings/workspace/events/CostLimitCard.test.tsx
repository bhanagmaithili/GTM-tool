import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { TooltipProvider, toast } from "@/shared/ui";
import { CostLimitCard } from "./CostLimitCard";

const api = vi.hoisted(() => ({ view: null as unknown, save: vi.fn(), setData: vi.fn() }));
vi.mock("@tanstack/react-query", async (load) => ({ ...(await load<object>()), useQueryClient: () => ({ setQueryData: api.setData }) }));
vi.mock("@/shared/api/generated/events/events", () => ({
  useGetEventConfig: () => ({ data: api.view, isLoading: false, error: null }),
  getGetEventConfigQueryKey: () => ["/api/v2/events/config"],
  saveEventConfig: api.save,
}));
vi.spyOn(toast, "success").mockImplementation(vi.fn() as never);
vi.spyOn(toast, "error").mockImplementation(vi.fn() as never);

const draw = () => render(<TooltipProvider><CostLimitCard /></TooltipProvider>);

beforeEach(() => {
  api.view = { cost_per_meeting_limit: {} };
  api.save.mockReset().mockImplementation(async (change: { cost_per_meeting_limit: object }) => ({ cost_per_meeting_limit: change.cost_per_meeting_limit }));
  api.setData.mockReset();
});

describe("Settings: Cost per meeting limit", () => {
  it("says not set while empty and saves a limit with its currency", async () => {
    draw();
    expect(screen.getByText(/Not set: the cost gate shows 'not set'/)).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Cost per meeting limit"), { target: { value: "1,500" } });
    fireEvent.change(screen.getByLabelText("Cost per meeting currency"), { target: { value: "GBP" } });
    fireEvent.click(screen.getByRole("button", { name: /save/i }));
    await waitFor(() => expect(api.save).toHaveBeenCalledWith({ cost_per_meeting_limit: { amount: 1500, currency: "GBP" } }));
  });

  it("clears the limit when the box is emptied and refuses a number that is not above zero", async () => {
    api.view = { cost_per_meeting_limit: { amount: "2000.00", currency: "USD" } };
    draw();
    const box = screen.getByLabelText("Cost per meeting limit");
    expect(box).toHaveValue("2000");
    fireEvent.change(box, { target: { value: "0" } });
    expect(screen.getByRole("alert")).toHaveTextContent("above zero");
    fireEvent.change(box, { target: { value: "" } });
    fireEvent.click(screen.getByRole("button", { name: /save/i }));
    await waitFor(() => expect(api.save).toHaveBeenCalledWith({ cost_per_meeting_limit: { amount: null, currency: "USD" } }));
  });
});
