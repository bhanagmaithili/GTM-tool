import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import type { AircallCheck, CallingSettings } from "@/shared/api/generated/model";
import { TooltipProvider } from "@/shared/ui";
import { CallingReps } from "./CallingReps";

const unsaved = { email: "dyuthith@beacon.li", aircall_user_id: null, aircall_user_email: null, aircall_number_id: null, aircall_number: null, set_up: false };
const view = {
  can_edit: true,
  reps: [
    { user: { id: "u1", name: "Dyuthith" }, ...unsaved },
    { user: { id: "u2", name: "Jacob" }, email: "jacob@beacon.li", aircall_user_id: 6, aircall_user_email: "jacob@beacon.li", aircall_number_id: 77, aircall_number: "+44 20", set_up: true },
  ],
} as unknown as CallingSettings;
const aircall: AircallCheck = {
  ok: true, detail: "ok", numbers: [{ id: 77, name: null, digits: "+44 20" }],
  users: [{ id: 5, name: "Dyuthith Din", email: "Dyuthith@beacon.li" }, { id: 6, name: "Jacob", email: "jacob@beacon.li" }],
};

describe("Reps in Aircall", () => {
  it("shows an email match as a suggestion, not a saved mapping, and saves them only when asked", async () => {
    const onMap = vi.fn().mockResolvedValue(undefined);
    render(<TooltipProvider><CallingReps view={view} aircall={aircall} onMap={onMap} /></TooltipProvider>);
    expect(screen.getByText("Suggested, not saved")).toBeInTheDocument();
    expect(screen.getByText("Suggested by email: Dyuthith Din")).toBeInTheDocument();
    expect(screen.getByLabelText<HTMLSelectElement>("Aircall user for Dyuthith").value).toBe("");
    expect(screen.getByLabelText<HTMLSelectElement>("Aircall user for Jacob").value).toBe("6");
    expect(onMap).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole("button", { name: "Save all suggested matches (1)" }));
    expect(onMap).toHaveBeenCalledTimes(1);
    expect(onMap).toHaveBeenCalledWith(view.reps[0], { aircall_user_id: 5, aircall_user_email: "Dyuthith@beacon.li" });
  });

  it("confirms one suggested match, or saves the suggested user picked from the empty select", async () => {
    const onMap = vi.fn().mockResolvedValue(undefined);
    render(<TooltipProvider><CallingReps view={view} aircall={aircall} onMap={onMap} /></TooltipProvider>);
    await userEvent.click(screen.getByRole("button", { name: "Confirm Dyuthith Din for Dyuthith" }));
    expect(onMap).toHaveBeenLastCalledWith(view.reps[0], { aircall_user_id: 5, aircall_user_email: "Dyuthith@beacon.li" });
    await userEvent.selectOptions(screen.getByLabelText("Aircall user for Dyuthith"), "5");
    expect(onMap).toHaveBeenCalledTimes(2);
  });
});
