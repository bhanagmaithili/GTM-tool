import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { AgencyActions } from "./AgencyActions";

const api = vi.hoisted(() => ({ ignore: vi.fn(), revisit: vi.fn(), refresh: vi.fn(), approve: vi.fn() }));

vi.mock("@/shared/api/generated/migration/migration", () => ({ ignoreAgencyAccount: api.ignore, revisitAgencyAccount: api.revisit }));
vi.mock("./useRefreshSourcing", () => ({ useRefreshSourcing: () => api.refresh, reportError: vi.fn() }));

describe("Agency actions", () => {
  beforeEach(() => {
    for (const mock of Object.values(api)) mock.mockReset();
    api.ignore.mockResolvedValue(undefined);
    api.revisit.mockResolvedValue(undefined);
  });

  it("approves, and leaves assigning to the backlog", () => {
    render(<AgencyActions id="r1" onApprove={api.approve} />);
    expect(screen.queryByRole("button", { name: "Assign to AE" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Approve" }));
    expect(api.approve).toHaveBeenCalledOnce();
  });

  it("ignores", async () => {
    render(<AgencyActions id="r1" onApprove={api.approve} />);
    fireEvent.click(screen.getByRole("button", { name: "Ignore" }));
    await waitFor(() => expect(api.ignore).toHaveBeenCalledWith("r1"));
    await waitFor(() => expect(api.refresh).toHaveBeenCalled());
  });

  it("won't set a revisit without a date", async () => {
    render(<AgencyActions id="r1" company="Acme" onApprove={api.approve} />);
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
