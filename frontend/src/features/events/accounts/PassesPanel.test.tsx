import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { PassesPanel } from "./PassesPanel";

const api = vi.hoisted(() => ({ data: {} as Record<string, unknown>, set: vi.fn(async () => ({})) }));
vi.mock("@tanstack/react-query", async (load) => ({ ...(await load<object>()), useQueryClient: () => ({ invalidateQueries: vi.fn(async () => undefined) }) }));
vi.mock("@/shared/api/generated/event-passes/event-passes", () => ({
  useListEventPasses: () => ({ data: api.data, isLoading: false, isError: false }),
  getListEventPassesQueryKey: () => ["passes"],
  setEventPassesIncluded: api.set,
  approveEventPass: vi.fn(), arrangeEventPass: vi.fn(), confirmEventPass: vi.fn(), declineEventPass: vi.fn(), nominateEventPass: vi.fn(),
}));

const list = (fields: object = {}) => ({ event_id: "e1", included: 0, used: 0, left: 0, items: [], can_nominate: true, can_arrange: true, can_set_included: true, suggestions: [], ...fields });
beforeEach(() => api.set.mockClear());

describe("Passes included box", () => {
  it("lets a user who may set it save the number of passes", async () => {
    api.data = list();
    render(<PassesPanel eventId="e1" />);
    const save = screen.getByRole("button", { name: "Save" });
    expect(save).toBeDisabled();
    fireEvent.change(screen.getByLabelText("Passes included in the package"), { target: { value: "3" } });
    fireEvent.click(save);
    await waitFor(() => expect(api.set).toHaveBeenCalledWith("e1", { passes_included: 3 }));
  });

  it("is not shown to someone who may not set it", () => {
    api.data = list({ can_set_included: false });
    render(<PassesPanel eventId="e1" />);
    expect(screen.queryByLabelText("Passes included in the package")).toBeNull();
    expect(screen.getByText("0 of 0 passes used")).toBeInTheDocument();
  });
});
