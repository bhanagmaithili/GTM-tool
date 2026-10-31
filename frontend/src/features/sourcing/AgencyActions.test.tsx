import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { AgencyActions } from "./AgencyActions";

const api = vi.hoisted(() => ({ assign: vi.fn(), ignore: vi.fn(), revisit: vi.fn(), refresh: vi.fn() }));

vi.mock("@/shared/api/generated/migration/migration", () => ({ assignAgencyAccount: api.assign, ignoreAgencyAccount: api.ignore, revisitAgencyAccount: api.revisit }));
vi.mock("@/shared/api/generated/team/team", () => ({ useListTeamMembers: () => ({ data: [{ id: "u1", name: "Ada", role: "ae" }] }) }));
vi.mock("./useRefreshSourcing", () => ({ useRefreshSourcing: () => api.refresh, reportError: vi.fn() }));

describe("Agency actions", () => {
  beforeEach(() => {
    for (const mock of Object.values(api)) mock.mockReset();
    api.assign.mockResolvedValue(undefined);
    api.ignore.mockResolvedValue(undefined);
    api.revisit.mockResolvedValue(undefined);
  });

  it("assigns to the person picked", async () => {
    render(<AgencyActions id="r1" />);
    fireEvent.click(screen.getByRole("button", { name: "Assign to AE" }));
    fireEvent.click(await screen.findByText("Ada"));
    await waitFor(() => expect(api.assign).toHaveBeenCalledWith("r1", { owner_id: "u1" }));
    await waitFor(() => expect(api.refresh).toHaveBeenCalled());
  });

  it("ignores", async () => {
    render(<AgencyActions id="r1" />);
    fireEvent.click(screen.getByRole("button", { name: "Ignore" }));
    await waitFor(() => expect(api.ignore).toHaveBeenCalledWith("r1"));
  });

  it("won't set a revisit without a date", async () => {
    render(<AgencyActions id="r1" company="Acme" />);
    fireEvent.click(screen.getByRole("button", { name: "Revisit" }));
    const dialog = within(screen.getByRole("dialog"));
    expect(dialog.getByText("Revisit Acme on")).toBeTruthy();
    const set = dialog.getByRole("button", { name: "Set" }) as HTMLButtonElement;
    expect(set.disabled).toBe(true);
    fireEvent.change(dialog.getByLabelText("Date"), { target: { value: "2026-12-01" } });
    fireEvent.click(set);
    await waitFor(() => expect(api.revisit).toHaveBeenCalledWith("r1", { on: "2026-12-01" }));
  });
});
