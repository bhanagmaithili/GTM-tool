import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { DraftCard, ReviewPage } from "@/shared/api/generated/model";
import { TooltipProvider } from "@/shared/ui";
import ReviewSendPage from "./ReviewSendPage";

const api = vi.hoisted(() => ({ data: null as unknown, confirm: 0 }));

vi.mock("@/shared/api/generated/linkedin-send/linkedin-send", () => ({ useGetMyLinkedinSend: () => ({ data: undefined }) }));
vi.mock("@tanstack/react-query", async (load) => ({ ...(await load<object>()), useQueryClient: () => ({ invalidateQueries: vi.fn() }) }));
vi.mock("./LeadNudges", () => ({ LeadNudges: () => null }));
vi.mock("./LinkedInSuggestions", () => ({ LinkedInSuggestions: () => <li>The Is this them cards</li>, useSuggestionCount: () => api.confirm })); // prettier-ignore
vi.mock("@/features/tasks/TaskWork", () => ({ TaskWork: () => null }));
vi.mock("@/features/tasks/useTaskWork", () => ({ useTaskWork: () => ({ setCall: vi.fn(), setTouch: vi.fn() }) }));
vi.mock("@/features/dealcycle/DealCycleTab", () => ({ DealCycleTab: () => null }));
vi.mock("@/shared/api/generated/deal-cycle/deal-cycle", () => ({ useGetDealCycleCount: () => ({ data: { count: 0 } }) }));
vi.mock("@/shared/api/generated/team/team", () => ({ useListTeamMembers: () => ({ data: [] }) }));
vi.mock("@/shared/api/generated/outreach/outreach", async (load) => ({
  ...(await load<object>()),
  useGetReviewPage: () => ({ data: api.data, isLoading: false, error: null, refetch: vi.fn() }),
}));

const waiting = { id: "w1", channel: "linkedin", channel_label: "LinkedIn", status: "waiting", opened: true, drafting: false, body: "Hi", contact: { id: "c1", name: "Test Person", title: null, phone: null, linkedin_url: null }, account: null } as unknown as DraftCard;
const page = (cards: DraftCard[]) => ({ rep: { id: "u1", name: "Rep" }, can_choose_rep: false, reply_decisions: [], paused: [], starts: [], finished: [], replies: [], due_today: [], overdue: [], approved: [], upcoming: [], sent_today: [], waiting_for_watchtower: cards }) as unknown as ReviewPage;
const at = (entry = "/review-send") =>
  render(
    <MemoryRouter initialEntries={[entry]}>
      <TooltipProvider>
        <ReviewSendPage />
      </TooltipProvider>
    </MemoryRouter>,
  );

describe("The Watchtower section of Review & send", () => {
  beforeEach(() => {
    api.confirm = 0;
    api.data = page([]);
  });

  it("shows with only suggestions, with the count in its title", () => {
    api.confirm = 2;
    at();
    const section = screen.getByRole("region", { name: "To send on LinkedIn" });
    expect(section).toHaveTextContent("2");
    expect(screen.getByText("The Is this them cards")).toBeInTheDocument();
    expect(screen.queryByText("Nothing waiting")).toBeNull();
  });

  it("shows with only waiting cards, and counts both together", () => {
    api.data = page([waiting]);
    api.confirm = 3;
    at();
    expect(screen.getByRole("region", { name: "To send on LinkedIn" })).toHaveTextContent("4");
  });

  it("is hidden when there are neither", () => {
    at();
    expect(screen.queryByRole("region", { name: "To send on LinkedIn" })).toBeNull();
  });

  it("does not show the rep's own questions on another rep's page", () => {
    api.confirm = 2;
    at("/review-send?rep=u2");
    expect(screen.queryByRole("region", { name: "To send on LinkedIn" })).toBeNull();
  });
});
