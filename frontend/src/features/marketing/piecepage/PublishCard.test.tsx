import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { PublishCard } from "./PublishCard";

const api = vi.hoisted(() => ({ fetch: vi.fn() }));
vi.mock("@/shared/api/http", () => ({ apiFetch: api.fetch }));
const toast = vi.hoisted(() => ({ success: vi.fn(), error: vi.fn() }));
vi.mock("@/shared/ui", async (original) => ({ ...(await original<object>()), toast }));

const row = (more: Record<string, unknown> = {}) => ({ piece_id: "p7", title: "Encore launch post", channel: "Newsletter", destination: "chat", state: "ready", publish_date: null, text: "The approved text", profile: null, profiles: [], post_address: null, posted_at: null, posted_by: null, can_mark_posted: true, note: "By hand: post it, then Mark as posted.", package: null, ...more });
const show = (rows: unknown[], id = "p7", fileList: unknown[] = [{ id: "f1", name: "cover.png", kind: "image", size: 10, url: "/x", is_cover: true }]) => {
  api.fetch.mockImplementation(async (url: unknown, init?: { method?: string }) => (String(url).includes("/files") ? { files: fileList, can_change: false } : init?.method === "POST" ? {} : { rows }));
  return render(<QueryClientProvider client={new QueryClient()}><MemoryRouter><PublishCard pieceId={id} /></MemoryRouter></QueryClientProvider>);
};
beforeEach(() => { api.fetch.mockReset(); toast.success.mockReset(); toast.error.mockReset(); Object.assign(navigator, { clipboard: { writeText: vi.fn().mockResolvedValue(undefined) } }); });

describe("The Publish card on the piece page", () => {
  it("shows the text, the files and the by-hand note; Mark as posted needs an address and posts it", async () => {
    show([row()]);
    expect(await screen.findByRole("region", { name: "Publish" })).toBeTruthy();
    expect(screen.getByText("The approved text")).toBeTruthy();
    expect(await screen.findByText("cover.png (cover)")).toBeTruthy();
    const button = screen.getByRole("button", { name: "Mark as posted" }) as HTMLButtonElement;
    expect(button.disabled).toBe(true);
    fireEvent.change(screen.getByPlaceholderText(/test address is fine/), { target: { value: "https://chat.example.com/t" } });
    expect(button.disabled).toBe(false);
    fireEvent.click(button);
    await waitFor(() => expect(api.fetch).toHaveBeenCalledWith("/api/v2/content-publish/p7/mark-posted", expect.objectContaining({ method: "POST" })));
  });
  it("is not shown for a piece with no publish row (not approved, or not on the new flow)", async () => {
    show([row({ piece_id: "other" })]);
    await waitFor(() => expect(api.fetch).toHaveBeenCalled());
    expect(screen.queryByRole("region", { name: "Publish" })).toBeNull();
  });
  it("a posted piece shows its result: when, by whom and the address", async () => {
    show([row({ state: "posted", can_mark_posted: false, posted_at: "2026-11-23T01:00:00", posted_by: "Harika", post_address: "https://www.beacon.li/x" })]);
    expect((await screen.findAllByText("Posted")).length).toBeGreaterThan(0);
    expect(screen.getByText(/by Harika/)).toBeTruthy();
    expect(screen.getByRole("link", { name: "https://www.beacon.li/x" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Mark as posted" })).toBeNull();
  });

  it("the text shown and Copy text carry a crm-file image as [image: <file name>], never the raw reference", async () => {
    const id = "11111111-2222-3333-4444-555555555555";
    show([row({ text: `Hello\n\n![Cover](crm-file:${id})\n\nBye` })], "p7", [{ id, name: "cover.png", kind: "image", size: 10, url: "/x", is_cover: true }]);
    expect(await screen.findByText(/\[image: cover\.png\]/)).toBeTruthy();
    expect(document.body.textContent).not.toContain("crm-file:");
    fireEvent.click(screen.getByRole("button", { name: "Copy text" }));
    await waitFor(() => expect(navigator.clipboard.writeText).toHaveBeenCalledWith("Hello\n\n[image: cover.png]\n\nBye"));
  });
});

