import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ReviewNumbersCard } from "./ReviewNumbersCard";

const state = vi.hoisted(() => ({ query: {} as Record<string, unknown>, save: vi.fn(), toast: { success: vi.fn(), error: vi.fn() } }));
vi.mock("./reviewNumbersApi", () => ({ useReviewNumbers: () => state.query, useSaveReviewNumbers: () => ({ mutateAsync: state.save, isPending: false }) }));
vi.mock("@/shared/ui", async (importOriginal) => ({ ...(await importOriginal<typeof import("@/shared/ui")>()), toast: state.toast }));

const cell = (site: string, field: string, label: string, over: Record<string, unknown> = {}) => ({ site, field, label, value: null, source: null, locked: false, entered_by: null, ...over });
const data = {
  month: "2026-11",
  sites: [
    { site: "capterra", name: "Capterra", cells: [cell("capterra", "count", "Review count"), cell("capterra", "rating", "Average rating", { value: 4.5, locked: true, source: "g2 sync" })] },
    { site: "gartner", name: "Gartner Peer Insights", cells: [cell("gartner", "new", "New reviews this month")] },
  ],
};

function show() {
  return render(
    <QueryClientProvider client={new QueryClient()}>
      <ReviewNumbersCard />
    </QueryClientProvider>,
  );
}

describe("ReviewNumbersCard", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    state.query = { isLoading: false, isError: false, data };
    state.save.mockResolvedValue({ saved: 1, skipped_synced: [] });
  });

  it("shows nothing when the server refuses the role", () => {
    state.query = { isLoading: false, isError: true };
    show();
    expect(screen.queryByText(/Enter this month/)).toBeNull();
  });

  it("saves only what was typed, for the chosen month", async () => {
    show();
    fireEvent.change(screen.getAllByRole("textbox")[0], { target: { value: "42" } });
    fireEvent.click(screen.getByRole("button", { name: "Save numbers" }));
    await waitFor(() => expect(state.save).toHaveBeenCalledWith({ month: expect.stringMatching(/^\d{4}-\d{2}$/), entries: [{ site: "capterra", field: "count", value: 42 }] }));
  });

  it("locks a number a synced source filled", () => {
    show();
    expect(screen.getByDisplayValue("4.5")).toBeDisabled();
    expect(screen.getByText(/From g2 sync/)).toBeTruthy();
  });
});
