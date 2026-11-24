import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeAll, describe, expect, it, vi } from "vitest";

import PiecePage from "./PiecePage";
import { stepsOf } from "./steps";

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
  api.fetch.mockImplementation(async (url: unknown) => (String(url).endsWith("/api/v2/me") ? { id: "r1", name: "Raghav", email: "t@b.li", role: "marketing", is_admin: false, capabilities: [], flags: {} } : String(url).includes("/files") ? { files: [], can_change: true } : { open: true }));
  return render(<QueryClientProvider client={new QueryClient()}><MemoryRouter initialEntries={["/marketing/pieces/p1"]}><Routes><Route path="/marketing/pieces/:id" element={<PiecePage />} /></Routes></MemoryRouter></QueryClientProvider>);
};

// The rich editor is loaded lazily (React.lazy -> Tiptap): load it once up front so no test pays for the first load, and wait generously for its toolbar.
beforeAll(async () => { await import("./PieceRichField"); }, 30_000);

describe("which editor a draft gets", () => {
  const draftPiece = { status: "draft", can_edit: true, can_review: false, can_submit: true, new_flow: true, rich_editor: true, readable: true, channel: "Blog articles" };
  it("an article of a rich channel with a plain Markdown body (readable switch on) gets the rich editor, not a bare textbox", async () => {
    open(piece({ ...draftPiece, kind: "article", body: "## A heading\n\nSome words." }));
    expect(await screen.findByRole("toolbar", { name: "Draft formatting" }, { timeout: 10_000 })).toBeTruthy();
  });
  it("an article whose body is a JSON page draft still opens on the Preview/Edit tabs", async () => {
    open(piece({ ...draftPiece, kind: "article", body: JSON.stringify({ h1: "Title", answer_first: "Short answer.", sections: [{ heading: "H", body: "B" }] }) }));
    expect(await screen.findByRole("tab", { name: "Preview" })).toBeTruthy();
    expect(screen.queryByRole("toolbar", { name: "Draft formatting" })).toBeNull();
  });
  it("a LinkedIn post (channel's setting) stays a plain textbox", async () => {
    open(piece({ ...draftPiece, kind: "post", channel: "LinkedIn company page", body: "Plain words" }));
    expect(await screen.findByRole("textbox", { name: "Draft" })).toBeTruthy();
    expect(screen.queryByRole("toolbar", { name: "Draft formatting" })).toBeNull();
  });
  it("a blog piece of kind post follows the channel (rich), and a person's Rich text choice beats the LinkedIn default", async () => {
    const { unmount } = open(piece({ ...draftPiece, kind: "post", editor: null, body: "Words" }));
    expect(await screen.findByRole("toolbar", { name: "Draft formatting" }, { timeout: 10_000 })).toBeTruthy();
    unmount();
    open(piece({ ...draftPiece, kind: "post", channel: "LinkedIn company page", editor: "rich", body: "Words" }));
    expect(await screen.findByRole("toolbar", { name: "Draft formatting" }, { timeout: 10_000 })).toBeTruthy();
  });
  it("a person's Plain choice gives a plain textbox even for an article", async () => {
    open(piece({ ...draftPiece, kind: "article", editor: "plain", rich_editor: false, body: "## Words" }));
    expect(await screen.findByRole("textbox", { name: "Draft" })).toBeTruthy();
    expect(screen.queryByRole("toolbar", { name: "Draft formatting" })).toBeNull();
  });
});

describe("attachments say what happened, on the page", () => {
  const upload = async () => {
    open(piece({ status: "draft", can_edit: true, can_review: false, new_flow: true }));
    const input = (await screen.findByLabelText("Choose files")) as HTMLInputElement;
    const png = new File([new Uint8Array([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a])], "tiny.png", { type: "image/png" });
    fireEvent.change(input, { target: { files: [png] } });
  };
  it("success: a status line 'Added 1 file.' that stays", async () => {
    await upload();
    expect(await screen.findByText("Added 1 file.")).toBeTruthy();
  });
  it("a refusal shows the server's words on the page, not only in a toast", async () => {
    open(piece({ status: "draft", can_edit: true, can_review: false, new_flow: true }));
    api.fetch.mockImplementation(async (url: unknown, init?: { method?: string }) => {
      if (init?.method === "POST") throw new Error("That file is not a PNG, JPEG, WebP or PDF.");
      return String(url).endsWith("/api/v2/me") ? { id: "r1", name: "R", email: "r@b.li", role: "marketing", is_admin: false, capabilities: [], flags: {} } : String(url).includes("/files") ? { files: [], can_change: true } : { open: true };
    });
    const input = (await screen.findByLabelText("Choose files")) as HTMLInputElement;
    fireEvent.change(input, { target: { files: [new File([new Uint8Array([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a])], "tiny.png", { type: "image/png" })] } });
    expect((await screen.findByRole("alert")).textContent).toContain("That file is not a PNG, JPEG, WebP or PDF.");
  });
});

describe("a reviewer's open comment puts the piece with its author", () => {
  const flow = [{ label: "Author review", kind: "review", person: "Harika" }, { label: "Approval", kind: "approve", person: "Raghav" }, { label: "Publish", kind: "publish", person: "Owner" }];
  it("the stepper puts Now on the author's step and Waiting on / the lock follow", async () => {
    const p = piece({ waiting_on_author: true, chain: [] }) as never;
    expect(stepsOf(p, null, flow).map((s) => `${s.label}:${s.state}`)).toEqual(["Author review:current", "Approval:waiting", "Publish:waiting"]);
    open(piece({ waiting_on_author: true, chain: [], can_review: false }));
    expect(await screen.findByText("Waiting on Harika")).toBeTruthy();
    expect(screen.getByText(/Locked\. In review: with Harika\./)).toBeTruthy();
  });
  it("without an open comment it is with the reviewer as before", async () => {
    open(piece({ waiting_on_author: false, can_review: false }));
    expect(await screen.findByText("Waiting on Raghav")).toBeTruthy();
  });
});
