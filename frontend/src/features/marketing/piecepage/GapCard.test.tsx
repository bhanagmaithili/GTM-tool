import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import PiecePage from "./PiecePage";

const api = vi.hoisted(() => ({ toast: vi.fn(), fetch: vi.fn(), piece: vi.fn(), approve: vi.fn(), back: vi.fn(), submit: vi.fn(), change: vi.fn(), comment: vi.fn() }));
vi.mock("@/shared/ui", async (original) => ({ ...(await original<Record<string, unknown>>()), toast: { success: api.toast, error: vi.fn() } }));
vi.mock("@/shared/api/http", () => ({ apiFetch: api.fetch }));
vi.mock("@/shared/api/generated/content/content", () => ({
  getGetContentPieceQueryKey: (id: string) => ["piece", id],
  getListContentPiecesQueryKey: () => ["pieces"],
  getGetContentPieceCountsQueryKey: () => ["counts"],
  useGetContentPiece: (_id: string, opts?: { query?: { enabled?: boolean } }) => ({ data: opts?.query?.enabled === false ? undefined : api.piece(), isLoading: false, isError: false }),
  useApproveContentPiece: () => ({ mutateAsync: api.approve, isPending: false }),
  useSendBackContentPiece: () => ({ mutateAsync: api.back, isPending: false }),
  useSubmitContentPiece: () => ({ mutateAsync: api.submit, isPending: false }),
  useChangeContentPiece: () => ({ mutateAsync: api.change, isPending: false }),
  useCommentOnContentPiece: () => ({ mutateAsync: api.comment, isPending: false }),
}));
vi.mock("@/shared/api/generated/client-facts/client-facts", () => ({ useListFactCustomers: () => ({ data: [{ id: "ac1", name: "Encore Health" }, { id: "ac2", name: "Zenith Corp" }] }) }));
vi.mock("@/shared/api/generated/team/team", () => ({ useListTeamMembers: () => ({ data: [{ id: "u1", name: "Rakesh Founder" }, { id: "u2", name: "Co Founder" }] }) }));
vi.mock("../review/CheckerPanel", () => ({ CheckerPanel: () => null }));
vi.mock("../review/PieceHistory", () => ({ PieceHistory: () => null }));

const piece = (more: Record<string, unknown> = {}) => ({
  id: "p1", title: "Encore launch", kind: "article", channel: "AI answers (AEO)", body: "Hello world", status: "in_review", events: [], chain: [],
  author: { id: "a1", name: "Harika" }, approver: { id: "r1", name: "Raghav" }, owner: { id: "r1", name: "Raghav" }, can_edit: false, can_review: true, can_submit: false, can_post: false, ...more,
});
const open = (data: object) => {
  api.piece.mockReturnValue(data);
  api.fetch.mockResolvedValue({ open: true });
  return render(<QueryClientProvider client={new QueryClient()}><MemoryRouter initialEntries={["/marketing/pieces/p1"]}><Routes><Route path="/marketing/pieces/:id" element={<PiecePage />} /></Routes></MemoryRouter></QueryClientProvider>);
};
const gap = { id: "g1", question: "How do I speed up enterprise SaaS implementations?", engine: "Google AI Overviews", cited_instead: ["Competitor A", "Competitor B"], first_seen: "2026-11-10", seen_weeks: 3, url: "/marketing/organic/ai-answers" };

describe("The gap this piece closes", () => {
  it("is shown for a piece that has a gap: question, engine, who is cited instead, since when, and a link", async () => {
    open(piece({ gap }));
    const card = await screen.findByRole("region", { name: "The gap this piece closes" });
    expect(card.textContent).toContain("How do I speed up enterprise SaaS implementations?");
    expect(card.textContent).toContain("Google AI Overviews");
    expect(card.textContent).toContain("Competitor A, Competitor B");
    expect(card.textContent).toContain("since 10 Nov, 3 weeks");
    expect(screen.getByRole("link", { name: "Open it on the AI answers page" }).getAttribute("href")).toBe("/marketing/organic/ai-answers");
  });
  it("is absent for a piece without one (null or missing)", async () => {
    const { unmount } = open(piece({ gap: null }));
    await screen.findByText("Encore launch");
    expect(screen.queryByText("The gap this piece closes")).toBeNull();
    unmount();
    open(piece());
    await screen.findByText("Encore launch");
    expect(screen.queryByText("The gap this piece closes")).toBeNull();
  });
  it("leaves out a line it has no value for (no engine, no weeks)", async () => {
    open(piece({ gap: { ...gap, engine: null, seen_weeks: null, first_seen: null, cited_instead: [] } }));
    const card = await screen.findByRole("region", { name: "The gap this piece closes" });
    expect(card.textContent).not.toContain("Engine");
    expect(card.textContent).not.toContain("Seen");
  });
});
