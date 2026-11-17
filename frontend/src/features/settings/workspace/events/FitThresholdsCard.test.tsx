import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { TooltipProvider, toast } from "@/shared/ui";
import { FitThresholdsCard } from "./FitThresholdsCard";

const api = vi.hoisted(() => ({ view: null as unknown, save: vi.fn(), setData: vi.fn() }));
vi.mock("@tanstack/react-query", async (load) => ({ ...(await load<object>()), useQueryClient: () => ({ setQueryData: api.setData }) }));
vi.mock("@/shared/api/generated/events/events", () => ({
  useGetEventConfig: () => ({ data: api.view, isLoading: false, error: null }),
  getGetEventConfigQueryKey: () => ["/api/v2/events/config"],
  saveEventConfig: api.save,
}));
vi.spyOn(toast, "success").mockImplementation(vi.fn() as never);
vi.spyOn(toast, "error").mockImplementation(vi.fn() as never);

const draw = () => render(<TooltipProvider><FitThresholdsCard /></TooltipProvider>);
const base = { fit_go_icp: 15, fit_go_tier1: 3, fit_small_icp: 8, fit_small_tier1: 1, cost_per_meeting_limit: {} };

beforeEach(() => {
  api.view = base;
  api.save.mockReset().mockImplementation(async (change: Record<string, unknown>) => ({ ...base, ...change }));
  api.setData.mockReset();
});

describe("Settings: Event fit thresholds", () => {
  it("shows the defaults, says the limit is not set, and saves a changed number with the limit", async () => {
    draw();
    expect(screen.getByLabelText("Go: ICP accounts with the right persona")).toHaveValue("15");
    expect(screen.getByLabelText("Go small: Tier 1 or active-deal accounts")).toHaveValue("1");
    expect(screen.getByText(/Not set: the cost gate shows 'not set'/)).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Go: ICP accounts with the right persona"), { target: { value: "12" } });
    fireEvent.change(screen.getByLabelText("Cost per meeting limit"), { target: { value: "1,500" } });
    fireEvent.change(screen.getByLabelText("Cost per meeting currency"), { target: { value: "GBP" } });
    fireEvent.click(screen.getByRole("button", { name: /save/i }));
    await waitFor(() => expect(api.save).toHaveBeenCalledWith({ fit_go_icp: 12, fit_go_tier1: 3, fit_small_icp: 8, fit_small_tier1: 1, cost_per_meeting_limit: { amount: 1500, currency: "GBP" } }));
  });

  it("refuses a Go small that asks for more than Go, and numbers that are not whole", () => {
    draw();
    fireEvent.change(screen.getByLabelText("Go small: ICP accounts with the right persona"), { target: { value: "20" } });
    expect(screen.getByRole("alert")).toHaveTextContent("Go small can't ask for more than Go");
    fireEvent.change(screen.getByLabelText("Go small: ICP accounts with the right persona"), { target: { value: "-1" } });
    expect(screen.getByRole("alert")).toHaveTextContent("whole numbers");
  });

  it("clears the limit when the box is emptied", async () => {
    api.view = { ...base, cost_per_meeting_limit: { amount: "2000.00", currency: "USD" } };
    draw();
    const box = screen.getByLabelText("Cost per meeting limit");
    expect(box).toHaveValue("2000");
    fireEvent.change(box, { target: { value: "" } });
    fireEvent.click(screen.getByRole("button", { name: /save/i }));
    await waitFor(() => expect(api.save).toHaveBeenCalledWith(expect.objectContaining({ cost_per_meeting_limit: { amount: null, currency: "USD" } })));
  });
});
