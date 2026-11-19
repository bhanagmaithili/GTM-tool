import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { DraftCard, ReviewPage } from "@/shared/api/generated/model";
import { TooltipProvider } from "@/shared/ui";
import ReviewSendPage from "./ReviewSendPage";

const api = vi.hoisted(() => ({ data: null as unknown, params: [] as unknown[] }));

vi.mock("@/shared/api/generated/linkedin-send/linkedin-send", () => ({ useGetMyLinkedinSend: () => ({ data: undefined }) }));
vi.mock("@tanstack/react-query", async (load) => ({ ...(await load<object>()), useQueryClient: () => ({ invalidateQueries: vi.fn() }) }));
vi.mock("./LeadNudges", () => ({ LeadNudges: () => null }));
vi.mock("./LinkedInSuggestions", () => ({ LinkedInSuggestions: () => null, useSuggestionCount: () => 0 })); // prettier-ignore
vi.mock("@/features/tasks/TaskWork", () => ({ TaskWork: () => null }));
vi.mock("@/features/tasks/useTaskWork", () => ({ useTaskWork: () => ({ setCall: vi.fn(), setTouch: vi.fn() }) }));
vi.mock("@/features/dealcycle/DealCycleTab", () => ({ DealCycleTab: () => null }));
vi.mock("@/shared/api/generated/deal-cycle/deal-cycle", () => ({ useGetDealCycleCount: () => ({ data: { count: 0 } }) }));
vi.mock("@/shared/api/generated/team/team", () => ({ useListTeamMembers: () => ({ data: [] }) }));
vi.mock("./DraftPanel", () => ({ DraftPanel: () => <p>The draft, open</p> }));
vi.mock("@/shared/api/generated/outreach/outreach", async (load) => ({
  ...(await load<object>()),
  useGetReviewPage: (params: unknown) => {
    api.params.push(params);
    return { data: api.data, isLoading: false, error: null, refetch: vi.fn() };
  },
}));

const card = { id: "d1", channel: "email", channel_label: "Email", status: "draft", opened: true, drafting: false, body: "Hello", contact: { id: "c1", name: "Test Person", title: null, phone: null }, account: null } as unknown as DraftCard;
const page = { rep: { id: "u1", name: "Test Rep" }, can_choose_rep: false, reply_decisions: [], paused: [], starts: [], finished: [], replies: [], due_today: [], overdue: [card], approved: [], upcoming: [], sent_today: [] } as unknown as ReviewPage;
const at = (entry: string) =>
  render(
    <MemoryRouter initialEntries={[entry]}>
      <TooltipProvider>
        <ReviewSendPage />
      </TooltipProvider>
    </MemoryRouter>,
  );

describe("A link to Review & send", () => {
  beforeEach(() => {
    api.data = page;
    api.params = [];
  });

  it("opens the draft it names", () => {
    at("/review-send?draft=d1");
    expect(screen.getByText("The draft, open")).toBeInTheDocument();
  });

  it("leaves drafts closed otherwise", () => {
    at("/review-send");
    expect(screen.queryByText("The draft, open")).not.toBeInTheDocument();
  });

  it("opens another rep's page when it names them", () => {
    at("/review-send?draft=d1&rep=u2");
    expect(api.params[api.params.length - 1]).toMatchObject({ rep_id: "u2" });
  });

  it("shows only the people a bell names, and says how to see everything", () => {
    at("/review-send?people=c1");
    expect(screen.getByText("Showing the 1 person this is about.")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Show all my steps" })).toBeInTheDocument();
    expect(screen.getByText("Test Person")).toBeInTheDocument();
  });

  it("leaves out everyone else", () => {
    at("/review-send?people=someone-else");
    expect(screen.getByText("None of the people this is about has a step waiting now.")).toBeInTheDocument();
    expect(screen.queryByText("Test Person")).not.toBeInTheDocument();
  });
});
