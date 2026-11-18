import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { ContentPieceDetail } from "@/shared/api/generated/model";
import { TooltipProvider } from "@/shared/ui";
import { PieceDetail } from "./PieceDetail";

const api = vi.hoisted(() => ({
  list: vi.fn(),
  detail: vi.fn(),
  approve: vi.fn(),
  change: vi.fn(),
  back: vi.fn(),
  submit: vi.fn(),
  mark: vi.fn(),
  link: vi.fn(),
  refresh: vi.fn(),
  refreshAll: vi.fn(),
  linksOn: { current: false },
  tool: { current: undefined as unknown },
}));
vi.mock("@/shared/api/generated/content/content", () => ({
  useListContentPieces: (params: { scope: string }) => ({ data: api.list(params.scope), isLoading: false, error: null }),
  useGetContentPieceCounts: () => ({ data: { waiting_on_me: 1, approving: 1 } }),
  useGetContentPiece: () => ({ data: api.detail(), isLoading: false, error: null }),
  useCreateContentPiece: () => ({ mutateAsync: vi.fn(), isPending: false }),
  useChangeContentPiece: () => ({ mutateAsync: api.change, isPending: false }),
  useCommentOnContentPiece: () => ({ mutateAsync: vi.fn(), isPending: false }),
  useApproveContentPiece: () => ({ mutateAsync: api.approve, isPending: false }),
  useSendBackContentPiece: () => ({ mutateAsync: api.back, isPending: false }),
  useSubmitContentPiece: () => ({ mutateAsync: api.submit, isPending: false }),
  useMarkContentPiecePosted: () => ({ mutateAsync: api.mark, isPending: false }),
  useGetContentPieceMeasure: () => ({ data: undefined, isLoading: false, error: null }),
  useRefreshContentPiecePublishStatus: () => ({ mutateAsync: api.refresh, isPending: false }),
  useRefreshContentPiecesPublishStatus: () => ({ mutateAsync: api.refreshAll, isPending: false }),
  useMakeContentApprovalLink: () => ({ mutateAsync: api.link, isPending: false }),
  useApproveContentPieceByLink: () => ({ mutateAsync: vi.fn(), isPending: false }),
  usePutContentApprovalSettings: () => ({ mutateAsync: vi.fn(), isPending: false }),
  useGetContentApprovalSettings: () => ({ data: { email_link_approval: api.linksOn.current, approvers: {}, chains: {}, role_holders: {} }, isLoading: false }),
  getGetContentApprovalSettingsQueryKey: () => ["approval-settings"],
  // The tool publish card (X-2) reads its piece's tool state: none here, so it shows nothing.
  useGetContentPieceToolPublish: () => ({ data: api.tool.current, isLoading: false, error: null }),
  useActOnContentPieceToolPublish: () => ({ mutateAsync: vi.fn(), isPending: false }),
  useChangeContentPieceToolDetails: () => ({ mutateAsync: vi.fn(), isPending: false }),
  useRefreshContentPieceToolStatus: () => ({ mutateAsync: vi.fn(), isPending: false }),
  getGetContentPieceToolPublishQueryKey: (id: string) => ["tool-publish", id],
  getGetContentPieceQueryKey: (id: string) => ["piece", id],
  getListContentPiecesQueryKey: () => ["pieces"],
  getGetContentPieceCountsQueryKey: () => ["piece-counts"],
}));
vi.mock("@/shared/api/generated/client-facts/client-facts", () => ({
  useListFactCustomers: () => ({ data: [{ id: "c1", name: "Encore Co" }] }),
  useListClientFacts: () => ({ data: [{ id: "f1", claim: "Cut onboarding from 14 to 6 weeks" }, { id: "f2", claim: "Saved $2M" }] }),
}));
vi.mock("@/shared/session/me", () => ({ useMe: () => ({ data: { id: "u1", role: "marketing_head", is_admin: false } }) }));
vi.mock("@/shared/api/generated/team/team", () => ({ useListTeamMembers: () => ({ data: [{ id: "u1", name: "Raghav" }] }) }));

const PERSON = { id: "u1", name: "Raghav" };
const DRAFT = JSON.stringify({ meta_title: "Pillar", slug: "pillar", h1: "AI for lending", answer_first: "Answer first.", sections: [{ heading: "One", body_md: "Text one." }], faq: [], cta: "Book a demo" });
const piece = (over: Partial<ContentPieceDetail> = {}): ContentPieceDetail => ({
  id: "p1", kind: "page", title: "Pillar page", channel: "Pillar Pages", program: null, body: DRAFT, link: null, status: "draft", author: { id: "u1", name: "Raghav" },
  owner: PERSON, approver: PERSON, approved_at: null, posted_url: null, posted_at: null, asset_id: null, account: null, facts: [], chain: [], created_at: "2026-11-16T05:00:00", updated_at: "2026-11-16T05:00:00",
  can_edit: true, can_submit: true, can_review: false, can_post: false, readable: true, check_issues: [{ rule: "Only", excerpt: "Text one", severity: "fail" }],
  events: [{ id: "e1", kind: "comment", by: null, body: `The agent's original draft, kept here if you replace it:\n\n${JSON.stringify({ h1: "Original" })}`, created_at: "2026-11-16T05:00:00" }], ...over,
});

function show() {
  return render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <TooltipProvider>
          <PieceDetail id="p1" onClose={() => undefined} />
        </TooltipProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("Review & send: readable drafts", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    api.linksOn.current = false;
    api.tool.current = undefined;
  });

  it("opens a page draft on a Preview with an Edit tab when the switch is on", () => {
    api.detail.mockReturnValue(piece());
    show();
    expect(screen.getByRole("heading", { name: "AI for lending" })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "Edit" })).toBeInTheDocument();
    expect(screen.queryByText(/"meta_title"/)).toBeNull();
    expect(screen.getByRole("button", { name: "Replace with the agent's original draft" })).toBeInTheDocument();
  });

  it("is the plain text box it always was when the switch is off", () => {
    api.detail.mockReturnValue(piece({ readable: false }));
    show();
    expect(screen.queryByRole("tab", { name: "Preview" })).toBeNull();
    expect(screen.getByLabelText("Draft")).toHaveValue(DRAFT);
  });

  it("saves the edited draft as the same JSON through the usual Save draft", async () => {
    api.detail.mockReturnValue(piece());
    const user = userEvent.setup();
    show();
    await user.click(screen.getByRole("tab", { name: "Edit" }));
    const h1 = await screen.findByLabelText("Headline (H1)");
    await user.clear(h1);
    await user.type(h1, "Better");
    await user.click(screen.getByRole("button", { name: "Save draft" }));
    const sent = api.change.mock.calls[0][0].data.body;
    expect(JSON.parse(sent)).toMatchObject({ h1: "Better", slug: "pillar", cta: "Book a demo" });
  });

  it("shows a reader the Preview only", () => {
    api.detail.mockReturnValue(piece({ can_edit: false, can_submit: false }));
    show();
    expect(screen.queryByRole("tab", { name: "Edit" })).toBeNull();
    expect(screen.getByRole("heading", { name: "AI for lending" })).toBeInTheDocument();
  });

  it("leaves other kinds as they were", () => {
    api.detail.mockReturnValue(piece({ kind: "post", readable: false, body: "Plain post" }));
    show();
    expect(screen.getByLabelText("Draft")).toHaveValue("Plain post");
  });
});
