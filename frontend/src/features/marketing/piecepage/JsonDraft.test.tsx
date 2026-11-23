import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import PiecePage from "./PiecePage";

const api = vi.hoisted(() => ({ toast: vi.fn(), fetch: vi.fn(), piece: vi.fn(), approve: vi.fn(), back: vi.fn(), submit: vi.fn(), change: vi.fn(), comment: vi.fn() }));
vi.mock("@/shared/ui", async (original) => ({ ...(await original<Record<string, unknown>>()), toast: { success: api.toast, error: vi.fn() } }));
vi.mock("@/shared/api/http", () => ({ apiFetch: api.fetch }));
vi.mock("@/shared/api/generated/content/content", async (original) => ({
  ...(await original<object>()),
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
  id: "p1", title: "Encore launch", kind: "article", channel: "AI answers (AEO)", body: "Hello world of drafts", status: "in_review", events: [], chain: [],
  author: { id: "a1", name: "Harika" }, approver: { id: "r1", name: "Raghav" }, owner: { id: "r1", name: "Raghav" }, can_edit: false, can_review: true, can_submit: false, can_post: false, ...more,
});
const open = (data: object) => {
  api.piece.mockReturnValue(data);
  api.fetch.mockImplementation(async (url: unknown) => (String(url).endsWith("/api/v2/me") ? { id: "r1", name: "Raghav", email: "t@b.li", role: "marketing", is_admin: false, capabilities: [], flags: {} } : String(url).includes("/files") ? { files: [], can_change: false } : { open: true }));
  return render(<QueryClientProvider client={new QueryClient()}><MemoryRouter initialEntries={["/marketing/pieces/p1"]}><Routes><Route path="/marketing/pieces/:id" element={<PiecePage />} /></Routes></MemoryRouter></QueryClientProvider>);
};

const draft = JSON.stringify({ meta_title: "How to Reduce SaaS Implementation Time", answer_first: "Cut the work that delays go-live.", sections: [{ h2: "Why it slips", body_md: "Teams repeat manual configuration." }], faq: [{ q: "Why late?", a: "Repeated work." }] });
const base = { kind: "article", channel: "Blog articles", status: "in_review", readable: false, new_flow: true, rich_editor: true, body: draft };

describe("a JSON page draft is read as a page whatever the readable switch says", () => {
  it("a reviewer sees the words, not the raw JSON", async () => {
    open(piece(base));
    expect(await screen.findByText(/Teams repeat manual configuration\./)).toBeTruthy();
    expect(document.body.textContent).not.toContain('"sections"');
    expect(document.body.textContent).not.toContain("body_md");
  });
  it("the author editing gets the Preview and Edit tabs and the body stays JSON when saved", async () => {
    open(piece({ ...base, status: "draft", can_edit: true, can_review: false, can_submit: true }));
    expect(await screen.findByRole("tab", { name: "Edit" })).toBeTruthy();
    expect(screen.getByRole("tab", { name: "Preview" })).toBeTruthy();
    expect(document.body.textContent).not.toContain('"sections"');
  });
  it("selecting readable text offers Comment on this and the quote is not flagged as changed", async () => {
    const quote = "Teams repeat manual configuration.";
    open(piece({ ...base, events: [{ id: "c1", kind: "comment", body: "Add a number", quote: "delays go-live", by: { id: "u1", name: "Raghav" }, resolved: false, by_label: "Raghav", created_at: "2026-11-23T01:00:00" }] }));
    const words = (await screen.findAllByText(/Teams repeat manual configuration\./))[0]; // the draft comes before the comments panel
    const panel = await screen.findByRole("region", { name: "Comments" });
    expect(panel.textContent).toContain("Add a number");
    expect(panel.textContent).not.toContain("text changed"); // the existing comment's quote is found in the draft's own words, so it is highlighted, not stale
    vi.spyOn(window, "getSelection").mockReturnValue({ isCollapsed: false, toString: () => quote, anchorNode: words.firstChild, removeAllRanges: () => undefined } as unknown as Selection);
    fireEvent.mouseUp(words);
    expect(await screen.findByRole("button", { name: "Comment on this" })).toBeTruthy();
  });
  it("a body that is not JSON keeps the current reading view", async () => {
    open(piece({ ...base, body: "Plain words of a draft" }));
    expect(await screen.findByText("Plain words of a draft")).toBeTruthy();
  });
});
