import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import PiecePage from "./PiecePage";
import { stepsOf } from "./steps";

const api = vi.hoisted(() => ({ fetch: vi.fn(), piece: vi.fn(), approve: vi.fn(), back: vi.fn(), submit: vi.fn(), change: vi.fn(), comment: vi.fn() }));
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
vi.mock("../review/CheckerPanel", () => ({ CheckerPanel: () => null }));
vi.mock("../review/PieceHistory", () => ({ PieceHistory: () => null }));

const piece = (more: Record<string, unknown> = {}) => ({
  id: "p1", title: "Encore launch", kind: "article", channel: "Blog articles", body: "Hello world", status: "in_review", events: [], chain: [],
  author: { id: "a1", name: "Harika" }, approver: { id: "r1", name: "Raghav" }, owner: { id: "r1", name: "Raghav" },
  can_edit: false, can_review: true, can_submit: false, can_post: false, ...more,
});
const open = (data: object, door = { open: true }) => {
  api.piece.mockReturnValue(data);
  api.fetch.mockResolvedValue(door);
  return render(<QueryClientProvider client={new QueryClient()}><MemoryRouter initialEntries={["/marketing/pieces/p1"]}><Routes><Route path="/marketing/pieces/:id" element={<PiecePage />} /></Routes></MemoryRouter></QueryClientProvider>);
};

describe("PiecePage", () => {
  beforeEach(() => { for (const f of Object.values(api)) f.mockReset(); api.approve.mockResolvedValue({}); api.back.mockResolvedValue({}); });

  it("has a prominent Back button to Review and send", async () => {
    open(piece());
    const link = await screen.findByRole("link", { name: /Back to Review and send/ });
    expect(link.getAttribute("href")).toBe("/marketing/review-send");
  });

  it("stays closed when the channel is not on the new flow", async () => {
    open(piece(), { open: false });
    expect(await screen.findByText("This piece opens in Review and send")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Approve" })).toBeNull();
  });

  it("approver view: Send back needs a note, then goes through the existing endpoint", async () => {
    open(piece());
    const sendBack = await screen.findByRole("button", { name: "Send back" });
    expect((sendBack as HTMLButtonElement).disabled).toBe(true);
    await userEvent.type(screen.getByLabelText(/Your note/), "Tighten the intro");
    await userEvent.click(sendBack);
    await waitFor(() => expect(api.back).toHaveBeenCalledWith({ pieceId: "p1", data: { body: "Tighten the intro" } }));
  });

  it("approver view: Approve calls the existing approve endpoint", async () => {
    open(piece());
    await userEvent.click(await screen.findByRole("button", { name: "Approve" }));
    await waitFor(() => expect(api.approve).toHaveBeenCalledWith({ pieceId: "p1", data: {} }));
  });

  it("owner view: edits and sends for review, with no Approve", async () => {
    open(piece({ status: "draft", can_edit: true, can_review: false, can_submit: true }));
    expect(await screen.findByRole("button", { name: "Send for review" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Approve" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Send back" })).toBeNull();
  });

  it("a reader sees the text and no buttons", async () => {
    open(piece({ can_review: false }));
    expect(await screen.findByDisplayValue("Hello world")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Approve" })).toBeNull();
    expect((screen.getByDisplayValue("Hello world") as HTMLTextAreaElement).readOnly).toBe(true);
  });
});

describe("needs attention", () => {
  it("shows the reason on the step the piece is on, in the stepper", async () => {
    open(piece({ status: "draft", can_edit: true, can_review: false, can_submit: true }), { open: true, needs_attention: "Studio sent back no draft text. Nothing was retried or spent." } as never);
    expect((await screen.findByRole("alert")).textContent).toBe("Studio sent back no draft text. Nothing was retried or spent.");
    expect(screen.getByText("Needs attention")).toBeTruthy();
  });
  it("marks only the current step", () => {
    const steps = stepsOf(piece({ status: "draft" }) as never, "Because");
    expect(steps.map((s) => s.state)).toEqual(["attention", "waiting", "waiting", "waiting"]);
    expect(steps[0].note).toBe("Because");
    expect(stepsOf(piece({ status: "draft" }) as never).map((s) => s.state)).toEqual(["current", "waiting", "waiting", "waiting"]);
  });
});

describe("stepsOf", () => {
  const base = piece() as never;
  it("walks Draft, Approval, Ready to publish, Posted", () => {
    expect(stepsOf(base).map((s) => `${s.label}:${s.state}`)).toEqual(["Draft:done", "Approval:current", "Ready to publish:waiting", "Posted:waiting"]);
  });
  it("counts the send-backs and shows the author's own chain step as Write", () => {
    const sent = piece({ status: "sent_back", events: [{ kind: "sent_back" }, { kind: "sent_back" }], chain: [{ label: "Product check", approver: { id: "a1", name: "Harika" }, state: "waiting" }, { label: "Final", approver: { id: "r1", name: "Raghav" }, state: "waiting" }] }) as never;
    const steps = stepsOf(sent);
    expect(steps[0]).toMatchObject({ label: "Draft", state: "current", note: "Sent back 2 times" });
    expect(steps.map((s) => s.label)).toEqual(["Draft", "Write", "Final", "Ready to publish", "Posted"]);
  });
  it("marks an approved piece ready and a posted one done", () => {
    expect(stepsOf(piece({ status: "approved" }) as never).map((s) => s.state)).toEqual(["done", "done", "current", "waiting"]);
    expect(stepsOf(piece({ status: "posted" }) as never).map((s) => s.state)).toEqual(["done", "done", "done", "done"]);
  });
});
