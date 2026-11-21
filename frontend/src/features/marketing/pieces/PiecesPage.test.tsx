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
});
