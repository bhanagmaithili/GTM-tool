import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { TooltipProvider } from "@/shared/ui";
import { CommunityPage } from "./CommunityPage";

const api = vi.hoisted(() => ({ list: vi.fn(), summary: vi.fn(), answered: vi.fn(), skip: vi.fn(), create: vi.fn() }));
vi.mock("@/shared/api/generated/community/community", () => ({
  useListCommunityCards: () => ({ data: api.list(), isLoading: false, error: null }),
  useGetCommunitySummary: () => ({ data: api.summary() }),
  useMarkCardAnswered: () => ({ mutateAsync: api.answered, isPending: false }),
  useSkipCommunityCard: () => ({ mutateAsync: api.skip, isPending: false }),
  useCreateCommunityCard: () => ({ mutateAsync: api.create, isPending: false }),
  getListCommunityCardsQueryKey: () => ["cards"],
  getGetCommunitySummaryQueryKey: () => ["card-summary"],
}));
vi.mock("@/shared/api/generated/team/team", () => ({ useListTeamMembers: () => ({ data: [{ id: "u1", name: "Harika" }] }) }));
vi.mock("@/shared/session/me", () => ({ useMe: () => ({ data: { id: "u1" } }) }));
vi.mock("@/features/tasks/RecordPicker", () => ({ RecordPicker: () => <input aria-label="Account" /> }));

const card = (over = {}) => ({
  id: "c1", platform: "reddit", thread_url: "https://reddit.com/r/sales/abc", asked_by_name: "u/pm_jo", question: "How do we shorten implementation timelines?", suggested_reply: "Start from the SOW.",
  owner: { id: "u1", name: "Harika" }, account: null, status: "new", answer_url: null, answered_at: null, answered_by: null, skip_reason: null, task_id: "t1", created_at: "2026-11-10T09:00:00", can_change: true, ...over,
});

const lastButton = (name: string) => screen.getAllByRole("button", { name }).slice(-1)[0];

function show() {
  return render(
    <QueryClientProvider client={new QueryClient()}>
      <TooltipProvider>
        <CommunityPage />
      </TooltipProvider>
    </QueryClientProvider>,
  );
}

describe("Community", () => {
  beforeEach(() => {
    api.list.mockReset().mockReturnValue([card(), card({ id: "c2", status: "answered", can_change: false, answer_url: "https://reddit.com/r/sales/abc/def", answered_at: "2026-11-11T10:00:00", question: "Best CPQ tool?", check_status: "not_checked", check_label: "Not checked (check is off)" })]);
    api.summary.mockReset().mockReturnValue({ open: 1, answered_this_week: 3, weeks: [{ week_start: "2026-11-09", answered: 3 }, { week_start: "2026-11-02", answered: 2 }] });
    api.answered.mockReset().mockResolvedValue({});
    api.skip.mockReset().mockResolvedValue({});
    api.create.mockReset().mockResolvedValue({});
  });

  it("shows the weekly answered count, the cards, and the link to our answer on an answered one", () => {
    show();
    expect(screen.getByText("answered this week", { exact: false })).toBeInTheDocument();
    expect(screen.getByText("How do we shorten implementation timelines?")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /^Our answer/ })).toHaveAttribute("href", "https://reddit.com/r/sales/abc/def");
    expect(screen.getAllByRole("button", { name: "Mark as answered" })).toHaveLength(1); // only the card this person may change
  });

  it("says Not checked (check is off) on an answered card, never Verified", () => {
    show();
    expect(screen.getByTestId("answer-check")).toHaveTextContent("Not checked (check is off)");
    expect(screen.queryByText("Verified live")).not.toBeInTheDocument();
  });

  it("will not mark a card answered without a web link, then sends the link", async () => {
    show();
    await userEvent.click(screen.getByRole("button", { name: "Mark as answered" }));
    await userEvent.click(lastButton("Mark as answered"));
    expect(screen.getByText("Paste the link to your reply")).toBeInTheDocument();
    expect(api.answered).not.toHaveBeenCalled();
    await userEvent.type(screen.getByLabelText("Link to your reply"), "https://reddit.com/r/sales/abc/xyz");
    await userEvent.click(lastButton("Mark as answered"));
    expect(api.answered).toHaveBeenCalledWith({ cardId: "c1", data: { answer_url: "https://reddit.com/r/sales/abc/xyz" } });
  });

  it("skips a card, and adds one only with a web link and a question", async () => {
    show();
    await userEvent.click(screen.getByRole("button", { name: "Skip" }));
    expect(api.skip).toHaveBeenCalledWith({ cardId: "c1", data: {} });
    await userEvent.click(screen.getByRole("button", { name: /Add a card/ }));
    await userEvent.click(screen.getByRole("button", { name: "Add the card" }));
    expect(screen.getByText("Paste the thread's web link")).toBeInTheDocument();
    expect(api.create).not.toHaveBeenCalled();
    await userEvent.type(screen.getByLabelText("Link to the thread"), "https://reddit.com/r/x/1");
    await userEvent.type(screen.getByLabelText("The question"), "What is the best way?");
    await userEvent.click(screen.getByRole("button", { name: "Add the card" }));
    expect(api.create).toHaveBeenCalledWith({ data: expect.objectContaining({ platform: "reddit", thread_url: "https://reddit.com/r/x/1", question: "What is the best way?", owner_id: "u1" }) });
  });
});
