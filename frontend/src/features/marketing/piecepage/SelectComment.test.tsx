import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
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


const draft = JSON.stringify({ meta_title: "How to Reduce SaaS Implementation Time", answer_first: "Cut the work that delays go-live.", sections: [{ h2: "Why it slips", body_md: "Teams repeat manual configuration.\n\nHandoffs take time and attention." }], faq: [] });
const base = { kind: "article", channel: "Blog articles", status: "in_review", readable: false, new_flow: true, rich_editor: true, body: draft };
const select = (anchor: Node, focus: Node, said: string) => vi.spyOn(window, "getSelection").mockReturnValue({ isCollapsed: false, toString: () => said, anchorNode: anchor, focusNode: focus, getRangeAt: () => ({ getBoundingClientRect: () => ({ top: 240 }) }), removeAllRanges: () => undefined } as unknown as Selection);

describe("Comment on this works inside the readable Preview of a JSON draft", () => {
  it("a click-drag inside one paragraph offers the button above the selection", async () => {
    open(piece(base));
    const words = (await screen.findAllByText(/Teams repeat manual configuration\./))[0];
    select(words.firstChild!, words.firstChild!, "Teams repeat manual configuration.");
    fireEvent.mouseUp(words);
    const button = await screen.findByRole("button", { name: "Comment on this" });
    expect(button.closest("div.absolute")).toBeTruthy(); // next to the selection, not at the foot of the article
  });
  it("a triple-click that ends at offset 0 of the NEXT block (even outside the draft) still offers it, and quotes the first block", async () => {
    open(piece(base));
    const words = (await screen.findAllByText(/Teams repeat manual configuration\./))[0];
    select(words.firstChild!, document.body, "Teams repeat manual configuration.\n\nHandoffs take time and attention.");
    fireEvent.mouseUp(words);
    fireEvent.click(await screen.findByRole("button", { name: "Comment on this" }));
    const composer = screen.getByRole("textbox", { name: "Comment on the selected text" });
    fireEvent.change(composer, { target: { value: "Which team?" } });
    fireEvent.keyDown(composer, { key: "Enter" }); // Enter posts
    await waitFor(() => expect(api.comment).toHaveBeenCalledWith({ pieceId: "p1", data: expect.objectContaining({ body: "Which team?", quote: "Teams repeat manual configuration." }) }));
  });
  it("the prefix and suffix come from the draft's own words, not the JSON around them", async () => {
    open(piece(base));
    const words = (await screen.findAllByText(/Teams repeat manual configuration\./))[0];
    select(words.firstChild!, words.firstChild!, "Teams repeat manual configuration.");
    fireEvent.mouseUp(words);
    fireEvent.click(await screen.findByRole("button", { name: "Comment on this" }));
    const composer = screen.getByRole("textbox", { name: "Comment on the selected text" });
    fireEvent.change(composer, { target: { value: "Note" } });
    fireEvent.keyDown(composer, { key: "Enter" }); // Enter posts
    await waitFor(() => expect(api.comment).toHaveBeenCalled());
    const data = api.comment.mock.calls[0][0].data;
    expect(data.prefix).toContain("Why it slips");
    expect(data.prefix).not.toContain("{");
    expect(data.suffix).toContain("Handoffs");
  });
  it("a selection outside the draft offers nothing", async () => {
    open(piece(base));
    await screen.findAllByText(/Teams repeat manual configuration\./);
    const other = document.createElement("p");
    document.body.appendChild(other);
    select(other, other, "Somewhere else");
    fireEvent.mouseUp((await screen.findAllByText(/Teams repeat manual configuration\./))[0]);
    expect(screen.queryByRole("button", { name: "Comment on this" })).toBeNull();
  });
});
