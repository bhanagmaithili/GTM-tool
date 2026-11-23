import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes, useLocation, useNavigate } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import PiecesPage from "./PiecesPage";

const api = vi.hoisted(() => ({ fetch: vi.fn() }));
vi.mock("@/shared/api/http", () => ({ apiFetch: api.fetch }));
const who = vi.hoisted(() => ({ admin: false }));
vi.mock("@/shared/session/me", () => ({ useMe: () => ({ data: { id: "me1", is_admin: who.admin } }) }));
vi.mock("../review/ApprovalSettingsDialog", () => ({ ApprovalSettingsDialog: () => <p>Approval settings dialog</p> }));
vi.mock("../review/NewPieceDialog", () => ({ NewPieceDialog: () => <p>New piece dialog</p> }));

const row = (more: Record<string, unknown> = {}) => ({ piece_id: "p1", title: "Encore launch", kind: "article", channel: "Blog articles", status: "in_review", waiting_on: "Raghav", waiting_on_id: "me1", author: "Harika", updated_at: "2026-11-20T05:00:00", ...more });
const Where = () => { const l = useLocation(); const back = useNavigate(); return <div><p>Piece page {l.pathname.split("/").pop()}</p><button type="button" onClick={() => back(-1)}>Back</button></div>; };
const asApi = (r: Record<string, unknown>) => ({ id: r.piece_id, title: r.title, kind: r.kind, channel: r.channel, status: r.status, author: r.author ? { id: "a1", name: r.author } : null, owner: r.waiting_on ? { id: r.waiting_on_id, name: r.waiting_on } : null, updated_at: r.updated_at }); // hand D's list: ContentPiece rows
const show = (rows: unknown[], entry = "/") => {
  api.fetch.mockImplementation(async (url: string) => (String(url).includes("/counts") ? { review: 3, pending: 5, ready: 2, published: 4, all_new_flow: 9 } : (rows as Record<string, unknown>[]).map(asApi)));
  render(<QueryClientProvider client={new QueryClient()}><MemoryRouter initialEntries={[entry]}><Routes><Route path="/marketing/pieces/:id" element={<Where />} /><Route path="*" element={<PiecesPage />} /></Routes></MemoryRouter></QueryClientProvider>);
};

describe("PiecesPage", () => {
  beforeEach(() => { api.fetch.mockReset(); who.admin = false; });

  it("opens a row on the piece page", async () => {
    show([row()]);
    const link = await screen.findByRole("link", { name: /Encore launch/ });
    expect(link.getAttribute("href")).toBe("/marketing/pieces/p1");
    expect(link.textContent).toContain("In review");
  });

  it("filters by where it is with a dropdown on the All tab, asking the server", async () => {
    show([row()], "/?tab=all");
    await screen.findByText("Encore launch");
    await userEvent.selectOptions(screen.getByLabelText("Where it is"), "approved");
    await waitFor(() => expect(api.fetch).toHaveBeenCalledWith("/api/v2/content-pieces?view=all&status=approved"));
  });

  it("Waiting on Me keeps only my pieces (All tab)", async () => {
    show([row(), row({ piece_id: "p2", title: "Other piece", waiting_on_id: "x9" })], "/?tab=all");
    await screen.findByText("Other piece");
    await userEvent.selectOptions(screen.getByLabelText("Waiting on"), "me");
    expect(screen.queryByText("Other piece")).toBeNull();
    expect(screen.getByText("Encore launch")).toBeTruthy();
  });

  it("says so when the server refuses", async () => {
    api.fetch.mockImplementation(async () => { throw new Error("Pieces is not open to you yet."); });
    render(<QueryClientProvider client={new QueryClient()}><MemoryRouter><PiecesPage /></MemoryRouter></QueryClientProvider>);
    expect(await screen.findByText("Pieces isn't open to you yet")).toBeTruthy();
  });

  it("says exactly this when there are no pieces, and has no Back button (it is a list page)", async () => {
    show([], "/?tab=all");
    expect(await screen.findByText("No pieces yet. Pieces appear here when a channel on the new flow starts one.")).toBeTruthy();
    expect(screen.queryByRole("link", { name: /Back/ })).toBeNull();
  });

  it("searches by title next to the filters, on one line", async () => {
    show([row(), row({ piece_id: "p2", title: "Other piece" })]);
    await screen.findByText("Other piece");
    await userEvent.type(screen.getByLabelText("Search pieces"), "encore");
    expect(screen.queryByText("Other piece")).toBeNull();
    expect(screen.getByText("1 of 2 pieces")).toBeTruthy();
  });

  it("shows a TEST-titled piece with a small Test tag instead of hiding it", async () => {
    show([row({ title: "TEST share kit Dec 2", is_test: true })]);
    expect(await screen.findByText("TEST share kit Dec 2")).toBeTruthy();
    expect(screen.getByText("Test")).toBeTruthy();
  });

  it("opens on To review with its count, asking the server for view=review; Pending approval, Ready to publish, Published and All carry theirs", async () => {
    show([row()]);
    await screen.findByText("Encore launch");
    const tabs = screen.getAllByRole("tab").map((t) => [t.textContent, t.getAttribute("aria-selected")]);
    expect(tabs).toEqual([["To review1", "true"], ["Pending approval5", "false"], ["Ready to publish2", "false"], ["Published4", "false"], ["All9", "false"]]);
    expect(api.fetch).toHaveBeenCalledWith("/api/v2/content-pieces?view=review");
    expect(screen.queryByLabelText("Where it is")).toBeNull(); // the tab says where; only All keeps the dropdowns
    expect(screen.queryByLabelText("Waiting on")).toBeNull();
  });

  it("Ready to publish and Published list view=ready / view=published rows (no staged, draft or test rows), Ready grouped by channel, and each tab's number equals the rows shown", async () => {
    show([row({ status: "approved", piece_id: "p1", title: "Ready one" }), row({ status: "approved", piece_id: "p2", title: "Ready two", channel: "LinkedIn" })], "/?tab=ready");
    expect(await screen.findByRole("link", { name: /Ready one/ })).toBeTruthy();
    expect(api.fetch).toHaveBeenCalledWith("/api/v2/content-pieces?view=ready");
    expect(screen.getAllByRole("heading", { level: 3 }).map((h) => h.textContent)).toEqual(["Blog articles", "LinkedIn"]);
    expect(screen.getAllByRole("link", { name: /Ready/ })).toHaveLength(2);
    expect(screen.getByRole("tab", { name: /^Ready to publish/ }).textContent).toBe("Ready to publish2"); // the count equals the two rows, not the stale 2 by chance
    await userEvent.click(screen.getByRole("tab", { name: /^Published/ }));
    await waitFor(() => expect(api.fetch).toHaveBeenCalledWith("/api/v2/content-pieces?view=published"));
    await waitFor(() => expect(screen.getByRole("tab", { name: /^Published/ }).textContent).toBe("Published2"));
  });

  it("every row opens its piece page, an approved one too (the Publish card is on the page)", async () => {
    show([row({ status: "approved", piece_id: "p9", title: "Ready one" }), row({ piece_id: "p2", title: "Other piece" })], "/?tab=all");
    expect((await screen.findByRole("link", { name: /Ready one/ })).getAttribute("href")).toBe("/marketing/pieces/p9");
    expect(screen.getByRole("link", { name: /Other piece/ }).getAttribute("href")).toBe("/marketing/pieces/p2");
  });

  it("says what an empty To review or Published tab means", async () => {
    show([]);
    expect(await screen.findByText("Nothing is waiting on you.")).toBeTruthy();
    await userEvent.click(screen.getByRole("tab", { name: /^Published/ }));
    expect(await screen.findByText("Nothing has been published yet.")).toBeTruthy();
  });

  it("Pending approval is what waits on someone else: it asks view=pending and says so when empty; no Approved tab exists", async () => {
    show([]);
    await userEvent.click(await screen.findByRole("tab", { name: /^Pending approval/ }));
    await waitFor(() => expect(api.fetch).toHaveBeenCalledWith("/api/v2/content-pieces?view=pending"));
    expect(await screen.findByText("Nothing is with another reviewer.")).toBeTruthy();
    expect(screen.queryByRole("tab", { name: /^Approved/ })).toBeNull();
  });

  it("tab=ready&piece= opens the piece page too: no tab has a side panel", async () => {
    show([], "/?tab=ready&piece=p7");
    expect(await screen.findByText("Piece page p7")).toBeTruthy();
  });

  it("a ?piece= on a list tab opens that piece's page (the pending link of a piece someone else reviews)", async () => {
    show([], "/?tab=pending&piece=p4");
    expect(await screen.findByText("Piece page p4")).toBeTruthy();
    await userEvent.click(screen.getByRole("button", { name: "Back" })); // the list was left behind under its own tab
    expect(await screen.findByRole("tab", { name: /^Pending approval/ })).toHaveAttribute("aria-selected", "true");
    expect(screen.queryByText("Piece page p4")).toBeNull();
  });

  it("New piece is for everyone; Approval settings is admin only", async () => {
    show([row()]);
    await userEvent.click(await screen.findByRole("button", { name: /New piece/ }));
    expect(screen.getByText("New piece dialog")).toBeTruthy();
    expect(screen.queryByRole("button", { name: /Approval settings/ })).toBeNull();
  });

  it("an admin opens Approval settings from the header", async () => {
    who.admin = true;
    show([row()]);
    await userEvent.click(await screen.findByRole("button", { name: /Approval settings/ }));
    expect(screen.getByText("Approval settings dialog")).toBeTruthy();
  });

  it("?dialog=approvals opens the approvals dialog (the Control panel link)", async () => {
    who.admin = true;
    show([row()], "/?dialog=approvals");
    expect(await screen.findByText("Approval settings dialog")).toBeTruthy();
  });
});
