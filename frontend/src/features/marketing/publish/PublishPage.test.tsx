import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import PublishPage from "./PublishPage";

const api = vi.hoisted(() => ({ fetch: vi.fn() }));
vi.mock("@/shared/api/http", () => ({ apiFetch: api.fetch }));
const toast = vi.hoisted(() => ({ success: vi.fn(), error: vi.fn() }));
vi.mock("@/shared/ui", async (original) => ({ ...(await original<object>()), toast }));

const profiles = [{ key: "u1", label: "Rakesh's profile", url: "https://www.linkedin.com/in/rakesh" }, { key: "company", label: "Company page", url: "https://www.linkedin.com/company/beacon" }];
const row = (more: Record<string, unknown> = {}) => ({ piece_id: "p1", title: "Encore launch post", channel: "LinkedIn company page", destination: "linkedin", state: "ready", publish_date: "2026-11-20T05:00:00", text: "**Hello** LinkedIn", profile: "u1", profiles, post_address: null, posted_at: null, posted_by: null, can_mark_posted: true, note: "By hand", ...more });
const show = (rows: unknown[]) => {
  api.fetch.mockImplementation(async (url: string) => (url.startsWith("/api/v2/content-publish") && !url.includes("/p1/") ? { rows } : {}));
  render(<QueryClientProvider client={new QueryClient()}><MemoryRouter><PublishPage /></MemoryRouter></QueryClientProvider>);
};

describe("PublishPage", () => {
  beforeEach(() => {
    api.fetch.mockReset();
    toast.success.mockReset();
    toast.error.mockReset();
    Object.assign(navigator, { clipboard: { writeText: vi.fn().mockResolvedValue(undefined) } });
    vi.spyOn(window, "open").mockReturnValue(null);
  });

  it("embedded (the Ready to publish tab), a row is a link to the piece page and no drawer opens", async () => {
    api.fetch.mockImplementation(async (url: string) => (url.startsWith("/api/v2/content-publish") ? { rows: [row()] } : {}));
    render(<QueryClientProvider client={new QueryClient()}><MemoryRouter><PublishPage embedded /></MemoryRouter></QueryClientProvider>);
    const link = await screen.findByRole("link", { name: /Encore launch post/ });
    expect(link.getAttribute("href")).toBe("/marketing/pieces/p1");
    fireEvent.click(link);
    expect(screen.queryByRole("complementary")).toBeNull();
  });

  it("has no link back to the old Review and send: it is a tab body now", async () => {
    show([]);
    await screen.findByText("Nothing to publish");
    expect(screen.queryByRole("link", { name: /Review and send/ })).toBeNull();
  });

  it("shows the agent's package (message, link, how to share) in the drawer", async () => {
    show([row({ package: { message_text: "Share this in chat.", captions: [], link: "https://beacon.li/x", how_to_share: ["Paste it in the channel"] } })]);
    fireEvent.click(await screen.findByText("Encore launch post"));
    expect(await screen.findByRole("region", { name: "Package" })).toBeTruthy();
    expect(screen.getByText("Share this in chat.")).toBeTruthy();
    expect(screen.getByText("Paste it in the channel")).toBeTruthy();
  });

  it("says plainly when nothing is open or ready", async () => {
    show([]);
    expect(await screen.findByText("Nothing to publish")).toBeTruthy();
  });

  it("is not open to someone the server refuses", async () => {
    api.fetch.mockRejectedValue(new Error("Publish is not open to you yet."));
    render(<QueryClientProvider client={new QueryClient()}><MemoryRouter><PublishPage /></MemoryRouter></QueryClientProvider>);
    expect(await screen.findByText("Publish isn't open to you yet")).toBeTruthy();
  });

  it("copies the text, opens the chosen profile, and marks posted only with an address", async () => {
    show([row()]);
    fireEvent.click(await screen.findByText("Encore launch post"));
    fireEvent.click(screen.getByRole("button", { name: "Copy text" }));
    await waitFor(() => expect(navigator.clipboard.writeText).toHaveBeenCalledWith("Hello LinkedIn"));
    fireEvent.click(screen.getByRole("button", { name: "Open LinkedIn" }));
    expect(window.open).toHaveBeenCalledWith("https://www.linkedin.com/in/rakesh", "_blank", "noopener,noreferrer");
    const mark = screen.getByRole("button", { name: "Mark as posted" });
    expect((mark as HTMLButtonElement).disabled).toBe(true);
    fireEvent.change(screen.getByLabelText(/Post address/), { target: { value: "https://www.linkedin.com/posts/x" } });
    fireEvent.click(mark);
    await waitFor(() => expect(api.fetch).toHaveBeenCalledWith("/api/v2/content-publish/p1/mark-posted", { method: "POST", body: JSON.stringify({ url: "https://www.linkedin.com/posts/x" }) }));
  });

  it("shows a Framer piece with no Mark as posted and no Open LinkedIn", async () => {
    show([row({ destination: "framer", can_mark_posted: false, profiles: [], profile: null, note: "Staged as a draft in Framer." })]);
    fireEvent.click(await screen.findByText("Encore launch post"));
    expect(screen.getByText("Staged as a draft in Framer.")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Mark as posted" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Open LinkedIn" })).toBeNull();
  });

  it("shows a posted piece with its address and who marked it", async () => {
    show([row({ state: "posted", can_mark_posted: false, post_address: "https://www.linkedin.com/posts/x", posted_at: "2026-11-21T05:00:00", posted_by: "Harika" })]);
    fireEvent.click(await screen.findByText("Encore launch post"));
    expect(screen.getByText("https://www.linkedin.com/posts/x")).toBeTruthy();
    expect(screen.getByText(/by Harika/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Mark as posted" })).toBeNull();
  });

  it("lets a share kit for the internal chat space be marked posted by hand, with an address", async () => {
    show([row({ piece_id: "p1", destination: "chat", can_mark_posted: true, profiles: [], note: "By hand: post it in the internal chat space." })]);
    fireEvent.click(await screen.findByText("Encore launch post"));
    expect(screen.getByText("Internal chat space", { selector: "dd" })).toBeTruthy();
    const button = screen.getByRole("button", { name: "Mark as posted" }) as HTMLButtonElement;
    expect(button.disabled).toBe(true);
    fireEvent.change(screen.getByPlaceholderText(/test address is fine/), { target: { value: "https://chat.example.com/test" } });
    fireEvent.click(button);
    await waitFor(() => expect(api.fetch).toHaveBeenCalledWith("/api/v2/content-publish/p1/mark-posted", { method: "POST", body: JSON.stringify({ url: "https://chat.example.com/test" }) }));
  });

  it("lists a TEST-titled approved piece with a Test tag", async () => {
    show([row({ title: "TEST share kit Dec 2", is_test: true, destination: "chat" })]);
    expect(await screen.findByText("TEST share kit Dec 2")).toBeTruthy();
    expect(screen.getByText("Test")).toBeTruthy();
  });

  it("shows the server's refusal on the drawer when Mark as posted is refused, and does not close", async () => {
    show([row({ destination: "youtube", profiles: [], profile: null, note: "By hand" })]);
    api.fetch.mockImplementation(async (url: string) => {
      if (url.endsWith("/mark-posted")) throw new Error("Only its author, the channel's owner, the person on its Publish step, or an admin can mark it as posted.");
      return url.startsWith("/api/v2/content-publish") && !url.includes("/p1/") ? { rows: [row({ destination: "youtube", profiles: [], profile: null })] } : {};
    });
    fireEvent.click(await screen.findByText("Encore launch post"));
    fireEvent.change(await screen.findByLabelText(/Post address/), { target: { value: "https://youtu.be/test" } });
    fireEvent.click(screen.getByRole("button", { name: "Mark as posted" }));
    expect((await screen.findByRole("alert")).textContent).toContain("person on its Publish step");
    expect(toast.error).toHaveBeenCalled();
  });

  it("a publish state this screen does not know shows as given and the row still renders", async () => {
    show([row({ state: "paused" })]);
    expect(await screen.findByText("Encore launch post")).toBeTruthy();
    expect(screen.getByText("paused")).toBeTruthy();
  });
});
