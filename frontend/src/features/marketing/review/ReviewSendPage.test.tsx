import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { ContentPieceDetail } from "@/shared/api/generated/model";
import { TooltipProvider } from "@/shared/ui";
import { ReviewSendPage } from "./ReviewSendPage";

const api = vi.hoisted(() => ({
  list: vi.fn(),
  detail: vi.fn(),
  approve: vi.fn(),
  back: vi.fn(),
  submit: vi.fn(),
}));
vi.mock("@/shared/api/generated/content/content", () => ({
  useListContentPieces: (params: { scope: string }) => ({ data: api.list(params.scope), isLoading: false, error: null }),
  useGetContentPieceCounts: () => ({ data: { waiting_on_me: 1, approving: 1 } }),
  useGetContentPiece: () => ({ data: api.detail(), isLoading: false, error: null }),
  useCreateContentPiece: () => ({ mutateAsync: vi.fn(), isPending: false }),
  useChangeContentPiece: () => ({ mutateAsync: vi.fn(), isPending: false }),
  useCommentOnContentPiece: () => ({ mutateAsync: vi.fn(), isPending: false }),
  useApproveContentPiece: () => ({ mutateAsync: api.approve, isPending: false }),
  useSendBackContentPiece: () => ({ mutateAsync: api.back, isPending: false }),
  useSubmitContentPiece: () => ({ mutateAsync: api.submit, isPending: false }),
  getGetContentPieceQueryKey: (id: string) => ["piece", id],
  getListContentPiecesQueryKey: () => ["pieces"],
  getGetContentPieceCountsQueryKey: () => ["piece-counts"],
}));
vi.mock("@/shared/api/generated/team/team", () => ({ useListTeamMembers: () => ({ data: [{ id: "u1", name: "Raghav" }] }) }));

const PERSON = { id: "u1", name: "Raghav" };
const piece = (over: Partial<ContentPieceDetail> = {}): ContentPieceDetail => ({
  id: "p1", kind: "post", title: "Encore launch post", channel: "LinkedIn company page", program: null, body: "We are at Encore.", link: null, status: "in_review", author: { id: "u2", name: "Harika" },
  owner: PERSON, approver: PERSON, approved_at: null, posted_url: null, posted_at: null, created_at: "2026-11-16T05:00:00", updated_at: "2026-11-16T05:00:00",
  can_edit: false, can_submit: false, can_review: true, events: [{ id: "e1", kind: "submitted", by: { id: "u2", name: "Harika" }, body: null, created_at: "2026-11-16T05:00:00" }], ...over,
});

function show() {
  return render(
    <QueryClientProvider client={new QueryClient()}>
      <TooltipProvider>
        <ReviewSendPage />
      </TooltipProvider>
    </QueryClientProvider>,
  );
}

describe("Marketing Review & send", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    api.list.mockReturnValue([piece()]);
    api.detail.mockReturnValue(piece());
  });

  it("lists the pieces waiting on you, with the counts on the tabs", () => {
    show();
    expect(screen.getByText("Encore launch post")).toBeInTheDocument();
    expect(screen.getByText("In review")).toBeInTheDocument();
    expect(screen.getByRole("radio", { name: "Waiting on me (1)" })).toBeInTheDocument();
    expect(screen.getByRole("radio", { name: "To approve (1)" })).toBeInTheDocument();
  });

  it("says so when nothing is waiting", () => {
    api.list.mockReturnValue([]);
    show();
    expect(screen.getByText("Nothing here")).toBeInTheDocument();
  });

  it("lets the approver approve, and needs a note before sending back", async () => {
    const user = userEvent.setup();
    show();
    await user.click(screen.getByText("Encore launch post"));
    expect(screen.getByRole("button", { name: "Send back" })).toBeDisabled();
    await user.type(screen.getByLabelText(/Your note/), "Add the booth number.");
    await user.click(screen.getByRole("button", { name: "Send back" }));
    expect(api.back).toHaveBeenCalledWith({ pieceId: "p1", data: { body: "Add the booth number." } });
    await user.click(screen.getByRole("button", { name: "Approve" }));
    expect(api.approve).toHaveBeenCalledWith({ pieceId: "p1" });
  });

  it("shows no Approve button to someone who may not review, and the draft read-only", async () => {
    api.detail.mockReturnValue(piece({ can_review: false }));
    const user = userEvent.setup();
    show();
    await user.click(screen.getByText("Encore launch post"));
    expect(screen.queryByRole("button", { name: "Approve" })).toBeNull();
    expect(screen.getByLabelText("Draft")).toHaveAttribute("readonly");
  });
});
