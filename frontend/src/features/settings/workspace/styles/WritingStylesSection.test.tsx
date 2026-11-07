import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { MeRead } from "@/shared/api/generated/model";
import { WritingStylesSection } from "./WritingStylesSection";

const api = vi.hoisted(() => ({ reps: null as unknown, one: null as unknown, reset: vi.fn(), asked: vi.fn() }));

vi.mock("@tanstack/react-query", async (load) => ({ ...(await load<object>()), useQueryClient: () => ({ setQueryData: vi.fn(), invalidateQueries: vi.fn() }) }));
vi.mock("@/shared/api/generated/outreach/outreach", () => ({
  useListRepStyles: () => ({ data: api.reps, isLoading: false, error: null }),
  useGetRepLearning: (params: unknown) => (api.asked(params), { data: api.one, isLoading: false, error: null }),
  getGetRepLearningQueryKey: () => ["learning"],
  getListRepStylesQueryKey: () => ["reps"],
  resetRepLearning: api.reset,
}));

describe("Settings: Writing styles", () => {
  beforeEach(() => {
    api.asked.mockReset();
    api.reset.mockReset().mockResolvedValue({});
    api.reps = [{ user_id: "u1", name: "Ada Rep", edits_kept: 5, proposed: 1, active: 2, off: 0 }];
    api.one = { user_id: "u1", enabled: true, can_switch: true, edits_kept: 5, rules: [{ id: "r1", message_type: "email", text: "You take out em dashes.", evidence: 3, status: "proposed" }] };
  });

  it("lists each rep with how many rules wait, are in use or are off, and opens one", () => {
    render(<WritingStylesSection canEdit me={{} as MeRead} />);
    expect(screen.getByText(/5 edits kept · 1 waiting for their OK · 2 in use · 0 off/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "See rules" }));
    expect(screen.getByText("You take out em dashes.")).toBeTruthy();
    expect(screen.getByText(/Waiting for their OK/)).toBeTruthy();
    expect(api.asked).toHaveBeenCalledWith({ user_id: "u1" });
  });

  it("forgets everything about one rep, and offers no way to change their rules", async () => {
    render(<WritingStylesSection canEdit me={{} as MeRead} />);
    fireEvent.click(screen.getByRole("button", { name: "See rules" }));
    expect(screen.queryByRole("button", { name: /Turn on|Turn off|OK, use it/ })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Forget it all" }));
    await waitFor(() => expect(api.reset).toHaveBeenCalledWith({ user_id: "u1" }));
  });

  it("says so when nothing has been learned", () => {
    api.reps = [];
    render(<WritingStylesSection canEdit me={{} as MeRead} />);
    expect(screen.getByText("Nothing learned yet.")).toBeTruthy();
  });
});
