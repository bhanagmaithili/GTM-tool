import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import Sequences from "./Sequences";

const api = vi.hoisted(() => ({
  list: vi.fn(),
  getSteps: vi.fn(),
  update: vi.fn(),
  listInstantlyCampaigns: vi.fn(),
}));
vi.mock("../lib/api", () => ({
  sequencesApi: { list: api.list, getSteps: api.getSteps, update: api.update },
  outreachApi: { listInstantlyCampaigns: api.listInstantlyCampaigns },
}));
vi.mock("../lib/AuthContext", () => ({ useAuth: () => ({ user: { id: "me", role: "sdr" } }) }));

const sequence = {
  id: "seq-1",
  name: "Enterprise",
  shared: false,
  owner_id: "me",
  step_count: 3,
  active_enrollment_count: 0,
  created_at: "",
  updated_at: "",
};
const savedSteps = [1440, 4320, 600].map((delay, order) => ({ id: `s${order}`, sequence_id: "seq-1", order, type: "call" as const, delay_minutes: delay }));

async function openEditor() {
  render(<Sequences />);
  fireEvent.click(await screen.findByRole("button", { name: "Edit" }));
}

describe("Sequence builder", () => {
  beforeEach(() => {
    api.list.mockReset().mockResolvedValue([sequence]);
    api.getSteps.mockReset();
    api.update.mockReset().mockResolvedValue(sequence);
    api.listInstantlyCampaigns.mockReset().mockResolvedValue({ campaigns: [] });
  });

  it("blocks Save when the saved steps fail to load, and recovers on retry", async () => {
    api.getSteps.mockRejectedValueOnce(new Error("Network down")).mockResolvedValueOnce(savedSteps);
    await openEditor();
    expect(await screen.findByRole("alert")).toHaveTextContent("Network down");
    const save = screen.getByRole("button", { name: "Save sequence" });
    expect(save).toBeDisabled();
    fireEvent.click(save);
    expect(api.update).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    await waitFor(() => expect(screen.getAllByText(/^STEP \d$/)).toHaveLength(3));
    expect(screen.getByRole("button", { name: "Save sequence" })).toBeEnabled();
  });

  it("shows each delay in the unit it was saved in and keeps typed minutes", async () => {
    api.getSteps.mockResolvedValue(savedSteps);
    await openEditor();
    const amounts = await screen.findAllByRole("spinbutton");
    expect(amounts.map((input) => (input as HTMLInputElement).value)).toEqual(["1", "3", "10"]);

    // Third step: switch to minutes and type 600 — it must stay 600 minutes.
    const unitSelects = screen.getAllByRole("combobox").filter((el) => (el as HTMLSelectElement).value === "hours");
    fireEvent.change(unitSelects[0], { target: { value: "minutes" } });
    for (const typed of ["6", "60", "600"]) fireEvent.change(amounts[2], { target: { value: typed } });
    expect((amounts[2] as HTMLInputElement).value).toBe("600");

    fireEvent.click(screen.getByRole("button", { name: "Save sequence" }));
    await waitFor(() => expect(api.update).toHaveBeenCalled());
    const payload = api.update.mock.calls[0][1];
    expect(payload.steps.map((s: { delay_minutes: number }) => s.delay_minutes)).toEqual([1440, 4320, 600]);
  });
});
