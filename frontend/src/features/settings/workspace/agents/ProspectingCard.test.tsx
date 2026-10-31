import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ProspectingCard } from "./ProspectingCard";

const api = vi.hoisted(() => ({ data: null as unknown, start: vi.fn() }));

vi.mock("@tanstack/react-query", async (load) => ({ ...(await load<object>()), useQueryClient: () => ({ invalidateQueries: vi.fn() }) }));
vi.mock("@/shared/api/generated/sourcing/sourcing", () => ({
  useGetProspectingBackfill: () => ({ data: api.data }),
  getGetProspectingBackfillQueryKey: () => ["backfill"],
  startProspectingBackfill: api.start,
}));

describe("Prospecting settings", () => {
  beforeEach(() => {
    api.start.mockReset();
    api.start.mockResolvedValue({ queued: 40, hours: 2 });
  });

  it("says how long the backfill takes before it starts", async () => {
    api.data = { accounts: 40, connected: true };
    render(<ProspectingCard editable />);
    fireEvent.click(screen.getByRole("button", { name: "Prospect 40 accounts" }));
    expect(screen.getByText(/about 2 hours/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Start" }));
    await waitFor(() => expect(api.start).toHaveBeenCalledOnce());
  });

  it("can't start until the slot is set up, or with nothing to do", () => {
    api.data = { accounts: 40, connected: false };
    const { rerender } = render(<ProspectingCard editable />);
    expect((screen.getByRole("button", { name: "Prospect 40 accounts" }) as HTMLButtonElement).disabled).toBe(true);
    api.data = { accounts: 0, connected: true };
    rerender(<ProspectingCard editable />);
    expect((screen.getByRole("button", { name: "Prospect 0 accounts" }) as HTMLButtonElement).disabled).toBe(true);
  });

  it("isn't there for someone who can't set up sourcing", () => {
    api.data = { accounts: 40, connected: true };
    const { container } = render(<ProspectingCard editable={false} />);
    expect(container.firstChild).toBeNull();
  });
});
