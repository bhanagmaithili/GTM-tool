import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import { PublishDrawer } from "./PublishDrawer";
import type { PublishRow } from "./publishApi";

const api = vi.hoisted(() => ({ fetch: vi.fn() }));
vi.mock("@/shared/api/http", () => ({ apiFetch: api.fetch }));
const row = { piece_id: "p7", title: "Encore launch post", channel: "Blog", destination: "framer", state: "ready", publish_date: null, text: "Body", profile: null, profiles: [], post_address: null, posted_at: null, posted_by: null, can_mark_posted: false, note: "A draft.", package: null } as unknown as PublishRow;

describe("the Publish record", () => {
  it("links back to the piece, lists its files, and is wide (70% of the screen, at least 45rem)", async () => {
    api.fetch.mockResolvedValue({ files: [{ id: "f1", name: "cover.png", kind: "image", size: 1200, url: "/x", is_cover: true }, { id: "f2", name: "brief.pdf", kind: "pdf", size: 5000, url: "/y", is_cover: false }], can_change: false });
    render(<QueryClientProvider client={new QueryClient()}><MemoryRouter><PublishDrawer row={row} onClose={() => undefined} /></MemoryRouter></QueryClientProvider>);
    expect(screen.getByRole("link", { name: "Open piece" }).getAttribute("href")).toBe("/marketing/pieces/p7");
    expect(await screen.findByText("cover.png (cover)")).toBeTruthy();
    expect(screen.getByText("brief.pdf")).toBeTruthy();
    expect(screen.getByLabelText("Publish: Encore launch post").className).toContain("w-[min(100vw,max(45rem,70vw))]");
  });
});
