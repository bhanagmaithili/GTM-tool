import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { IgnoredRow } from "@/shared/api/generated/model";
import { IgnoredAccounts } from "./IgnoredAccounts";

const state = vi.hoisted(() => ({
  rows: [] as IgnoredRow[],
  params: [] as Record<string, unknown>[],
  unignore: vi.fn(),
  invalidate: vi.fn(),
  toastSuccess: vi.fn(),
}));

vi.mock("@tanstack/react-query", async (load) => ({ ...(await load<object>()), useQueryClient: () => ({ invalidateQueries: state.invalidate }) }));
vi.mock("@/shared/api/generated/sourcing/sourcing", () => ({
  useListIgnoredSourcedAccounts: (params: Record<string, unknown>) => {
    state.params.push(params);
    return { isLoading: false, error: null, data: { items: state.rows, total: state.rows.length, limit: 50, offset: 0, counts: { by_reason: { review_later: 1 }, by_motion: { M1: 1 }, all: 382 } }, refetch: vi.fn() };
  },
  getListIgnoredSourcedAccountsQueryKey: () => ["ignored"],
  unignoreSourcedAccounts: state.unignore,
  useGetSourcingAccount: () => ({ data: undefined, isLoading: false, error: null }),
}));
vi.mock("@/shared/ui", async (load) => ({ ...(await load<object>()), toast: { success: state.toastSuccess, error: vi.fn(), info: vi.fn() } }));

const setAside: IgnoredRow = {
  id: "row-1",
  company_id: "co-1",
  company_name: "1Password",
  domain: "1password.com",
  motion: "M1",
  reason: "review_later",
  ignored_by: { id: "u-1", name: "Rakesh" },
  ignored_at: "2026-11-05T04:16:31Z",
  review_after: "2027-05-05",
  note: "Set aside by Rakesh (5 Nov cleanup, not_a_fit); comes back on 2027-05-05 for a fresh qualification.",
  note_by: "Rakesh",
};

describe("Ignored accounts", () => {
  beforeEach(() => {
    state.rows = [setAside];
    state.params = [];
    state.unignore.mockReset().mockResolvedValue({ changed: 1, skipped: [] });
  });

  it("shows who set each aside, why and when it comes back, across the motions", () => {
    render(<IgnoredAccounts />, { wrapper: MemoryRouter });
    const row = screen.getByText("1Password").closest("tr") as HTMLElement;
    expect(within(row).getByText("M1 Enterprise")).toBeTruthy();
    expect(within(row).getByText("Review later")).toBeTruthy();
    expect(within(row).getByText("Rakesh")).toBeTruthy();
    expect(within(row).getByText(/Set aside by Rakesh/)).toBeTruthy();
    expect(screen.getByText(/1 shown of 382 ignored/)).toBeTruthy();
    expect(state.params[state.params.length - 1]).toMatchObject({ section: "sales", motion: undefined, sort: "comes_back" });

    fireEvent.change(screen.getByLabelText("Motion"), { target: { value: "M2" } });
    expect(state.params[state.params.length - 1]).toMatchObject({ motion: "M2", offset: 0 });
  });

  it("un-ignores with an optional note", async () => {
    render(<IgnoredAccounts />, { wrapper: MemoryRouter });
    fireEvent.click(screen.getByRole("button", { name: "Un-ignore" }));
    fireEvent.change(screen.getByPlaceholderText("Added to the account's thread"), { target: { value: "Raised a round" } });
    const dialog = screen.getByRole("dialog");
    fireEvent.click(within(dialog).getByRole("button", { name: "Un-ignore" }));

    await waitFor(() => expect(state.unignore).toHaveBeenCalledWith({ ids: ["row-1"], note: "Raised a round" }));
    expect(state.toastSuccess).toHaveBeenCalledWith("1 back in Account Research for review");
    expect(state.invalidate).toHaveBeenCalled();
  });
});
