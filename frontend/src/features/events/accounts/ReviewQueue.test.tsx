import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ReviewQueue } from "./ReviewQueue";

const api = vi.hoisted(() => ({ queue: vi.fn(), detail: vi.fn(), approve: vi.fn(), bulk: vi.fn(), ignore: vi.fn(), reopen: vi.fn() }));
vi.mock("@/shared/api/generated/event-accounts/event-accounts", () => ({
  getListEventAccountsQueryKey: (id: string) => ["accounts", id],
  getGetEventAccountReviewQueryKey: (id: string) => ["review", id],
  matchEventAccount: vi.fn(),
  useGetEventAccountReview: () => ({ data: api.queue(), isLoading: false, isError: false }),
  useGetEventAccountReviewDetail: () => ({ data: api.detail(), isLoading: false, isError: false }),
  useApproveEventAccount: () => ({ mutateAsync: api.approve, isPending: false }),
  useApproveEventAccountGroup: () => ({ mutateAsync: api.bulk, isPending: false }),
  useIgnoreEventAccount: () => ({ mutateAsync: api.ignore, isPending: false }),
  useReopenEventAccount: () => ({ mutateAsync: api.reopen, isPending: false }),
}));
vi.mock("@/shared/api/generated/sequences/sequences", () => ({ useListSequences: () => ({ data: [] }) }));
vi.mock("@/features/accounts/AccountTimeline", () => ({ AccountTimeline: () => <div>Timeline of the account</div> }));

const item = (fields: object) => ({ id: "r1", name: "Acme Corp", domain: "acme.com", matched: true, group: "new_to_beacon", review_state: "pending", ...fields });
const inGroup = (items: object[], group: string) => items.filter((i) => (i as { group: string }).group === group).length;
const queue = (state: string, items: object[], can: boolean) => ({
  event_id: "e1",
  state,
  can_approve: can,
  pending: items.length,
  ignored: 0,
  approved: 0,
  by_group: { new_to_beacon: inGroup(items, "new_to_beacon"), already_prospected: inGroup(items, "already_prospected"), active_deal: 0, existing_customer: 0, not_attending_but_should: 0 },
  items,
});
const detail = (fields: object = {}) => ({
  row_id: "r1", event_id: "e1", account_id: "a1", name: "Acme Corp", review_state: "pending", group: "new_to_beacon", rule: "New to Beacon: no people, no deals and no status.", flags: [],
  people: { total: 0, do_not_contact: 0, unsubscribed: 0, left_out_reasons: {} }, history: [], can_approve_now: true, ...fields,
});

const show = (state: "pending" | "ignored" = "pending") =>
  render(
    <MemoryRouter>
      <QueryClientProvider client={new QueryClient()}>
        <ReviewQueue eventId="e1" state={state} />
      </QueryClientProvider>
    </MemoryRouter>,
  );

describe("the event accounts review queue", () => {
  beforeEach(() => {
    Object.values(api).forEach((fn) => fn.mockReset());
    api.approve.mockResolvedValue({});
    api.ignore.mockResolvedValue({});
    api.reopen.mockResolvedValue({});
    api.detail.mockReturnValue(detail());
  });

  it("tags a company that came from the fit research", () => {
    api.queue.mockReturnValue(queue("pending", [item({ source: "fit_research", research: { evidence: "named_person", titles: ["VP Support"], source_url: "https://x.example/a", icp_verdict: "fit", persona_match: "yes", edition: 2025 } }), item({ id: "r2", name: "Globex", source: "import" })], true));
    show();
    expect(screen.getAllByText("From fit research")).toHaveLength(1);
    const why = screen.getByTestId("fit-research");
    expect(why).toHaveTextContent("Named person");
    expect(why).toHaveTextContent("VP Support");
    expect(why).toHaveTextContent("ICP: fit");
    expect(screen.getByRole("link", { name: "Source" })).toHaveAttribute("href", "https://x.example/a");
  });

  it("groups the waiting companies with a count per group and flags the ones that need linking", () => {
    api.queue.mockReturnValue(queue("pending", [item({}), item({ id: "r2", name: "Globex", group: "already_prospected" }), item({ id: "r3", name: "Nobody", matched: false })], true));
    show();
    expect(screen.getByText("New to Beacon")).toBeInTheDocument();
    expect(screen.getByText("Already prospected")).toBeInTheDocument();
    expect(screen.getByText("Acme Corp")).toBeInTheDocument();
    expect(screen.getByText("Link the account first")).toBeInTheDocument();
  });

  it("gives an approver the buttons, and Ignore waits for a comment", async () => {
    api.queue.mockReturnValue(queue("pending", [item({})], true));
    show();
    fireEvent.click(screen.getByRole("button", { name: "Review Acme Corp" }));
    expect(await screen.findByText("New to Beacon: no people, no deals and no status.")).toBeInTheDocument();
    expect(screen.getByText("Timeline of the account")).toBeInTheDocument();
    const ignore = screen.getByRole("button", { name: "Ignore" });
    expect(ignore).toBeDisabled();
    fireEvent.change(screen.getByRole("textbox"), { target: { value: "Competitor" } });
    expect(ignore).toBeEnabled();
    fireEvent.click(ignore);
    await waitFor(() => expect(api.ignore).toHaveBeenCalledWith({ eventId: "e1", rowId: "r1", data: { comment: "Competitor" } }));
    fireEvent.click(screen.getByRole("button", { name: "Review Acme Corp" }));
    fireEvent.click(await screen.findByRole("button", { name: "Approve and add to event" }));
    await waitFor(() => expect(api.approve).toHaveBeenCalledWith({ eventId: "e1", rowId: "r1", data: { comment: null } }));
  });

  it("shows marketing the queue read-only: waiting for an approver, no buttons", async () => {
    api.queue.mockReturnValue(queue("pending", [item({})], false));
    show();
    expect(screen.getAllByText(/Waiting for review by an approver/).length).toBeGreaterThan(0);
    fireEvent.click(screen.getByRole("button", { name: "Review Acme Corp" }));
    await screen.findByText("New to Beacon: no people, no deals and no status.");
    expect(screen.queryByRole("button", { name: "Approve and add to event" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Ignore" })).toBeNull();
  });

  it("will not approve a company that is not linked to an account", async () => {
    api.queue.mockReturnValue(queue("pending", [item({ matched: false })], true));
    api.detail.mockReturnValue(detail({ account_id: null, can_approve_now: false, flags: [{ key: "unmatched", label: "Link the account first.", blocking: true }] }));
    show();
    fireEvent.click(screen.getByRole("button", { name: "Review Acme Corp" }));
    expect(await screen.findByRole("button", { name: "Approve and add to event" })).toBeDisabled();
  });

  it("shows an ignored company's comment, who and when, and lets an approver re-open it with a comment", async () => {
    api.queue.mockReturnValue(queue("ignored", [item({ review_state: "ignored", review_comment: "Competitor", reviewed_by: { id: "u1", name: "Annie" }, reviewed_at: "2026-11-16T10:00:00Z" })], true));
    api.detail.mockReturnValue(detail({ review_state: "ignored" }));
    show("ignored");
    expect(screen.getByText(/Competitor/)).toBeInTheDocument();
    expect(screen.getByText(/Annie/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Review Acme Corp" }));
    const reopen = await screen.findByRole("button", { name: "Re-open" });
    expect(reopen).toBeDisabled();
    fireEvent.change(screen.getByRole("textbox"), { target: { value: "Rep asked" } });
    fireEvent.click(reopen);
    await waitFor(() => expect(api.reopen).toHaveBeenCalledWith({ eventId: "e1", rowId: "r1", data: { comment: "Rep asked" } }));
  });

  const counted = (can: boolean) => ({
    ...queue("pending", [item({}), item({ id: "r2", name: "Globex" }), item({ id: "r3", name: "Held Co" })], can),
    groups: [{ group: "new_to_beacon", pending: 3, eligible: 2, flagged: 1 }],
  });

  it("shows the counts per group and, for an approver, a confirm that names the count and approves only the unflagged ones", async () => {
    api.queue.mockReturnValue(counted(true));
    api.bulk.mockResolvedValue({ approved: 2, skipped: [] });
    show();
    expect(screen.getByText("3 waiting · 2 can be approved together · 1 need a look")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Approve 2 with no flags" }));
    expect(await screen.findByText("Approve 2 in New to Beacon?")).toBeInTheDocument();
    fireEvent.change(screen.getByRole("textbox"), { target: { value: "Checked the list" } });
    fireEvent.click(screen.getByRole("button", { name: "Approve 2" }));
    await waitFor(() => expect(api.bulk).toHaveBeenCalledWith({ eventId: "e1", data: { group: "new_to_beacon", expected_count: 2, comment: "Checked the list" } }));
    expect(screen.getByRole("button", { name: "Review Held Co" })).toBeInTheDocument(); // the flagged one keeps its own flow
  });

  it("re-shows the fresh count when the number changed and approves nothing", async () => {
    api.queue.mockReturnValue(counted(true));
    const { ApiError } = await import("@/shared/api/http");
    api.bulk.mockRejectedValue(new ApiError(409, "Conflict", "The number changed", [], { eligible: 1 }));
    show();
    fireEvent.click(screen.getByRole("button", { name: "Approve 2 with no flags" }));
    fireEvent.click(await screen.findByRole("button", { name: "Approve 2" }));
    expect(await screen.findByText(/The count changed to 1/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Approve 1" })).toBeInTheDocument();
  });

  it("shows a non-approver the counts but no bulk button", () => {
    api.queue.mockReturnValue(counted(false));
    show();
    expect(screen.getByText("3 waiting · 2 can be approved together · 1 need a look")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /with no flags/ })).toBeNull();
    expect(screen.getAllByText(/Waiting for review by an approver/).length).toBeGreaterThan(0);
  });
});
