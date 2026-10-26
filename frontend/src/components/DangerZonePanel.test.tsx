import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import DangerZonePanel from "./DangerZonePanel";

const resetData = vi.fn();
vi.mock("../lib/api", () => ({
  accountSourcingApi: { resetData: (...args: unknown[]) => resetData(...args) },
}));

describe("DangerZonePanel", () => {
  beforeEach(() => {
    resetData.mockReset();
    resetData.mockResolvedValue({ scope: "workspace", summary: { companies_deleted: 3 } });
  });

  it("keeps each wipe disabled until its own phrase is typed", async () => {
    render(<DangerZonePanel />);
    const workspaceButton = screen.getByRole("button", { name: /Clear Workspace/ });
    const sourcingButton = screen.getByRole("button", { name: /Clear Account Sourcing/ });
    expect(workspaceButton).toBeDisabled();
    expect(sourcingButton).toBeDisabled();

    // The old RESET prompt, a lowercase phrase and the other action's phrase
    // don't unlock it.
    const workspaceInput = screen.getByLabelText(/to confirm/, { selector: "#danger-zone-workspace" });
    for (const attempt of ["RESET", "clear workspace", "CLEAR ACCOUNT SOURCING"]) {
      fireEvent.change(workspaceInput, { target: { value: attempt } });
      expect(workspaceButton).toBeDisabled();
    }

    fireEvent.change(workspaceInput, { target: { value: " CLEAR WORKSPACE " } });
    expect(workspaceButton).toBeEnabled();
    expect(sourcingButton).toBeDisabled();

    fireEvent.click(workspaceButton);
    await waitFor(() => expect(resetData).toHaveBeenCalledWith("workspace"));
    expect(resetData).toHaveBeenCalledTimes(1);
    expect(await screen.findByRole("status")).toHaveTextContent("Companies deleted: 3");
  });

  it("shows a failed wipe instead of swallowing it", async () => {
    resetData.mockRejectedValueOnce(new Error("Server said no"));
    render(<DangerZonePanel />);
    fireEvent.change(screen.getByLabelText(/to confirm/, { selector: "#danger-zone-account-sourcing" }), { target: { value: "CLEAR ACCOUNT SOURCING" } });
    fireEvent.click(screen.getByRole("button", { name: /Clear Account Sourcing/ }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Server said no");
  });
});
