import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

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
const ev = (more: Record<string, unknown>) => ({ id: "e", kind: "comment", body: "", by: { id: "u1", name: "Raghav" }, by_label: "Raghav", resolved: false, created_at: "2026-11-23T01:00:00", ...more });
beforeEach(() => { api.fetch.mockReset(); api.approve.mockReset().mockResolvedValue({ status: "approved" }); api.comment.mockReset().mockResolvedValue({}); api.change.mockReset().mockResolvedValue({}); });

describe("the draft, Edit and the lock reason", () => {
  it("a locked piece says why (In review: with <name>), Approved, Posted", async () => {
    const { unmount } = open(piece());
    expect(await screen.findByText(/Locked\. In review: with Raghav\./)).toBeTruthy();
    unmount();
    open(piece({ status: "approved", can_review: false }));
    expect(await screen.findByText(/Locked\. Approved\./)).toBeTruthy();
  });
  it("LinkedIn and newsletter pieces edit as plain text; Save draft returns to the reading view with an Edit button", async () => {
    open(piece({ kind: "post", status: "draft", can_edit: true, can_review: false, can_submit: true, body: "Line one\n\nLine two" }));
    const box = (await screen.findByRole("textbox", { name: "Draft" })) as HTMLTextAreaElement;
    fireEvent.change(box, { target: { value: "Line one\n\nLine two changed" } });
    fireEvent.click(screen.getByRole("button", { name: "Save draft" }));
    expect(await screen.findByRole("button", { name: "Edit" })).toBeTruthy();
    expect(screen.queryByRole("textbox", { name: "Draft" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Edit" }));
    expect(await screen.findByRole("textbox", { name: "Draft" })).toBeTruthy();
  });
  it("the files box and what is still needed show on the piece page (new flow)", async () => {
    open(piece({ status: "draft", can_edit: true, can_review: false, new_flow: true, required_missing: [{ field: "cta", reason: "A call to action is needed." }] }));
    expect(await screen.findByRole("status", { name: "Still needed before review" })).toBeTruthy();
    expect(screen.getByText("A call to action is needed.")).toBeTruthy();
    expect(await screen.findByRole("region", { name: /files|attachments/i })).toBeTruthy();
  });
});

describe("comments", () => {
  it("lists newest first with the quoted passage, resolved ones marked, and 'text changed' when the quote is gone", async () => {
    open(piece({ events: [ev({ id: "c1", body: "Older note", quote: "world of drafts", prefix: "Hello ", suffix: "" }), ev({ id: "c2", body: "Newer note", quote: "a sentence that was removed" }), ev({ id: "r1", kind: "comment_resolved", comment_id: "c1", body: "" })] }));
    const panel = await screen.findByRole("region", { name: "Comments" });
    const text = panel.textContent ?? "";
    expect(text.indexOf("Newer note")).toBeLessThan(text.indexOf("Older note"));
    expect(text).toContain("a sentence that was removed");
    expect(text).toContain("text changed");
    expect(text).toContain("Resolved");
    expect(text).toContain("(1 open)");
  });
  it("Resolve posts to the piece's comment resolve route; the sticky composer sends a comment and clears", async () => {
    open(piece({ events: [ev({ id: "c2", body: "Newer note" })] }));
    fireEvent.click(await screen.findByRole("button", { name: "Resolve" }));
    await waitFor(() => expect(api.fetch).toHaveBeenCalledWith("/api/v2/content-pieces/p1/comments/c2/resolve", { method: "POST" }));
    const box = screen.getByRole("textbox", { name: "Add a comment" }) as HTMLTextAreaElement;
    fireEvent.change(box, { target: { value: "Please add a number." } });
    fireEvent.click(screen.getByRole("button", { name: "Comment" }));
    await waitFor(() => expect(api.comment).toHaveBeenCalledWith({ pieceId: "p1", data: { body: "Please add a number." } }));
    await waitFor(() => expect(box.value).toBe(""));
  });
  it("selecting text offers Comment on this and the comment carries the quote with its prefix and suffix", async () => {
    open(piece());
    const draft = (await screen.findByLabelText("Draft preview")).parentElement!;
    const node = draft.querySelector("p, div")!.firstChild ?? draft.firstChild!;
    vi.spyOn(window, "getSelection").mockReturnValue({ isCollapsed: false, toString: () => "world", anchorNode: node, removeAllRanges: () => undefined } as unknown as Selection);
    fireEvent.mouseUp(draft);
    fireEvent.click(await screen.findByRole("button", { name: "Comment on this" }));
    fireEvent.change(screen.getByRole("textbox", { name: "Add a comment" }), { target: { value: "Which world?" } });
    fireEvent.click(screen.getByRole("button", { name: "Comment" }));
    await waitFor(() => expect(api.comment).toHaveBeenCalledWith({ pieceId: "p1", data: { body: "Which world?", quote: "world", prefix: "Hello ", suffix: " of drafts" } }));
  });
});

describe("Approve", () => {
  it("with open comments it asks first ('1 comment is still open: approve anyway?') and the note goes with the approval and is cleared", async () => {
    open(piece({ events: [ev({ id: "c1", body: "Still open" })] }));
    fireEvent.change(await screen.findByLabelText(/Your note/), { target: { value: "Looks good" } });
    fireEvent.click(screen.getByRole("button", { name: "Approve" }));
    expect(await screen.findByText("1 comment is still open: approve anyway?")).toBeTruthy();
    expect(api.approve).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Approve anyway" }));
    await waitFor(() => expect(api.approve).toHaveBeenCalledWith({ pieceId: "p1", data: { note: "Looks good" } }));
    await waitFor(() => expect((screen.getByLabelText(/Your note/) as HTMLTextAreaElement).value).toBe(""));
  });
  it("with no open comments it approves at once, with no note when none is written", async () => {
    open(piece());
    fireEvent.click(await screen.findByRole("button", { name: "Approve" }));
    await waitFor(() => expect(api.approve).toHaveBeenCalledWith({ pieceId: "p1", data: {} }));
  });
});
