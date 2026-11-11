import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { IgnoredNudges } from "./IgnoredNudges";

const api = vi.hoisted(() => ({ ignored: vi.fn(), restore: vi.fn(() => Promise.resolve()) }));
vi.mock("@/shared/api/generated/deal-cycle/deal-cycle", () => ({
  useGetIgnoredNudges: api.ignored, restoreIgnoredNudge: api.restore, getGetIgnoredNudgesQueryKey: () => ["ignored"], getGetDealCycleReviewQueryKey: () => ["review"], getGetDealCycleCountQueryKey: () => ["count"],
})); // prettier-ignore

const item = { id: "c1", kind: "draft", deal_id: "d1", deal: "Acme - Beacon", title: "Thanks", who_id: "u1", who: "Bhavya", at: "2026-11-11T10:00:00", reason: "Not relevant", can_restore: true };
const show = () =>
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <IgnoredNudges />
      </MemoryRouter>
    </QueryClientProvider>,
  );

describe("ignored nudges", () => {
  beforeEach(() => api.restore.mockClear());

  it("is closed by default, lists who, when and why, and restores one", async () => {
    api.ignored.mockReturnValue({ data: { items: [item], signals: [], people: [] } });
    show();
    const section = screen.getByText("Ignored nudges (1)").closest("details")!;
    expect(section.open).toBe(false);
    expect(screen.getByText(/Bhavya ignored it on .*: Not relevant/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Restore" }));
    await waitFor(() => expect(api.restore).toHaveBeenCalledWith("draft", "c1"));
  });

  it("shows admins the reasons used, and flags a very short Other reason", () => {
    api.ignored.mockReturnValue({ data: { items: [{ ...item, reason: "n/a", vague: true }, item], signals: [], people: [], top_reasons: "Not relevant 9, Already handled outside the CRM 5" } });
    show();
    expect(screen.getByText("Reasons used in the last 30 days: Not relevant 9, Already handled outside the CRM 5")).toBeTruthy();
    expect(screen.getAllByText("Very short reason")).toHaveLength(1);
  });

  it("shows admins the count per person and a filter, and shows nothing when nothing is ignored", () => {
    api.ignored.mockReturnValue({ data: { items: [item], signals: [{ person_id: "u1", person: "Bhavya", last_7: 3, last_30: 12, made_30: 20, reasons: "Not relevant 9" }], people: [{ id: "u1", name: "Bhavya" }] } });
    show();
    expect(screen.getByText("Bhavya: 12 ignored of 20 in 30 days (3 in the last 7). Not relevant 9")).toBeTruthy();
    expect(screen.getByRole("combobox", { name: "Show ignored by" })).toBeTruthy();
  });

  it("renders nothing without ignored nudges", () => {
    api.ignored.mockReturnValue({ data: { items: [], signals: [], people: [] } });
    const { container } = render(
      <QueryClientProvider client={new QueryClient()}>
        <MemoryRouter>
          <IgnoredNudges />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    expect(container.textContent).toBe("");
  });
});
