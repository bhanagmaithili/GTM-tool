import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import { TooltipProvider } from "@/shared/ui";
import type { AnalyticsScope } from "../useAnalyticsScope";
import { ActivityView } from "./ActivityView";

const h = vi.hoisted(() => ({ list: vi.fn() }));

vi.mock("@/shared/api/generated/analytics/analytics", () => ({
  useGetAnalyticsActivity: () => ({
    data: {
      sdrs: [], aes: [], others: [], sdr_targets: {}, ae_targets: {}, campaign: null,
      no_rep: { emails: 0, calls: 0, linkedin: 0, meetings: 0, unassigned_calls: 1, unassigned_emails: 0, unassigned_linkedin: 1 },
    },
  }),
  useGetAnalyticsUnassignedActivity: (params: unknown) => h.list(params),
}));
vi.mock("./CampaignCard", () => ({ CampaignCard: () => null }));

const scope: AnalyticsScope = { windowDays: 7, from: "", to: "", reps: [], geo: [] };

describe("Unassigned touches", () => {
  it("opens the list behind the Unassigned figure, with who owns the account and why it counts for nobody", async () => {
    h.list.mockReturnValue({
      isLoading: false,
      isError: false,
      data: {
        total: 2, all_total: 2, offset: 0, limit: 200,
        items: [
          { at: "2026-11-14T10:00:00", channel: "call", kind: "call", person: "Lost Lee", account: "Orphan Co", why: "Nobody owns the account · made by Sam SDR", account_owner: "" },
          { at: "2026-11-14T09:00:00", channel: "linkedin", kind: "send", person: "Stray Lee", account: null, why: "No account on the person · made by Sam SDR", account_owner: "" },
        ],
      },
    });
    render(
      <QueryClientProvider client={new QueryClient()}>
        <TooltipProvider>
          <MemoryRouter>
            <ActivityView scope={scope} />
          </MemoryRouter>
        </TooltipProvider>
      </QueryClientProvider>,
    );
    await userEvent.click(screen.getByRole("button", { name: "2 touches" }));
    expect(screen.getByText("Showing 2 of 2")).toBeInTheDocument();
    expect(screen.getByText(/Nobody owns the account · made by Sam SDR/)).toBeInTheDocument();
    expect(screen.getByText(/No account on the person/)).toBeInTheDocument();
  });
});
