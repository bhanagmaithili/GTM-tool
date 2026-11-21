import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import PiecesPage from "./PiecesPage";

const api = vi.hoisted(() => ({ fetch: vi.fn() }));
vi.mock("@/shared/api/http", () => ({ apiFetch: api.fetch }));
vi.mock("@/shared/session/me", () => ({ useMe: () => ({ data: { id: "me1" } }) }));

const row = (more: Record<string, unknown> = {}) => ({ piece_id: "p1", title: "Encore launch", kind: "article", channel: "Blog articles", status: "in_review", waiting_on: "Raghav", waiting_on_id: "me1", author: "Harika", updated_at: "2026-11-20T05:00:00", ...more });
const show = (rows: unknown[]) => {
  api.fetch.mockResolvedValue({ rows, channels: ["Blog articles"] });
  render(<QueryClientProvider client={new QueryClient()}><MemoryRouter><PiecesPage /></MemoryRouter></QueryClientProvider>);
};

describe("PiecesPage", () => {
  beforeEach(() => { api.fetch.mockReset(); });

  it("opens a row on the piece page", async () => {
    show([row()]);
    const link = await screen.findByRole("link", { name: /Encore launch/ });
    expect(link.getAttribute("href")).toBe("/marketing/pieces/p1");
    expect(link.textContent).toContain("In review");
  });

  it("filters by where it is with a dropdown, asking the server", async () => {
    show([row()]);
    await screen.findByText("Encore launch");
    await userEvent.selectOptions(screen.getByLabelText("Where it is"), "approved");
    await waitFor(() => expect(api.fetch).toHaveBeenLastCalledWith("/api/v2/content-publish/pieces?status=approved"));
  });

  it("Waiting on Me keeps only my pieces", async () => {
    show([row(), row({ piece_id: "p2", title: "Other piece", waiting_on_id: "x9" })]);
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
    show([]);
    expect(await screen.findByText("No pieces yet. Pieces appear here when a channel on the new flow starts one.")).toBeTruthy();
    expect(screen.queryByRole("link", { name: /Back/ })).toBeNull();
  });

  it("searches by title next to the dropdowns, on one line", async () => {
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
});
