import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { BrevoDraftBlock } from "./BrevoDraftBlock";
import type { BrevoDraft } from "./publishApi";

const api = vi.hoisted(() => ({ fetch: vi.fn() }));
vi.mock("@/shared/api/http", () => ({ apiFetch: api.fetch }));
const toast = vi.hoisted(() => ({ success: vi.fn(), error: vi.fn() }));
vi.mock("@/shared/ui", async (original) => ({ ...(await original<object>()), toast }));

const brevo = (more: Partial<BrevoDraft> = {}): BrevoDraft => ({
  subject: "Your go-live is late.", preheader: "Where the weeks go.", sender: "Beacon <news@beacon.li>", list_ids: [12], link: "https://beacon.li/x?utm_source=brevo", can_create: true, reason: null,
  campaign_id: null, campaign_url: null, made_at: null, updated_at: null, status_text: null, ...more,
});
const last = <T,>(items: T[]) => items[items.length - 1] as T;
const show = (b: BrevoDraft) => render(<QueryClientProvider client={new QueryClient()}><BrevoDraftBlock pieceId="p1" brevo={b} /></QueryClientProvider>);

describe("BrevoDraftBlock", () => {
  beforeEach(() => {
    api.fetch.mockReset().mockResolvedValue({});
    toast.success.mockReset();
    toast.error.mockReset();
  });

  it("shows the package and asks first; nothing is called until the person confirms", async () => {
    show(brevo());
    expect(screen.getByText("Your go-live is late.")).toBeTruthy();
    expect(screen.getByText("Beacon <news@beacon.li>")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Create the Brevo draft" }));
    expect(await screen.findByText("This creates a DRAFT in Brevo. Nothing is sent.")).toBeTruthy();
    expect(api.fetch).not.toHaveBeenCalled();
    fireEvent.click(last(screen.getAllByRole("button", { name: "Create the Brevo draft" })));
    await waitFor(() => expect(api.fetch).toHaveBeenCalledWith("/api/v2/content-publish/p1/brevo-draft", { method: "POST" }));
    await waitFor(() => expect(toast.success).toHaveBeenCalledWith("Brevo draft created. Nothing was sent."));
  });

  it("Cancel calls nothing", async () => {
    show(brevo());
    fireEvent.click(screen.getByRole("button", { name: "Create the Brevo draft" }));
    fireEvent.click(await screen.findByRole("button", { name: "Cancel" }));
    expect(api.fetch).not.toHaveBeenCalled();
  });

  it("once made it shows the campaign id and 'Draft in Brevo, not sent', and the button updates the same draft", async () => {
    show(brevo({ campaign_id: 501, campaign_url: "https://app.brevo.com/marketing-campaign/edit/501", made_at: "2026-11-22T10:00:00", updated_at: "2026-11-22T10:00:00", status_text: "Draft in Brevo, not sent" }));
    expect(screen.getByText("Draft in Brevo, not sent")).toBeTruthy();
    expect(screen.getByText(["#", 501].join(""))).toBeTruthy();
    expect(screen.getByRole("link", { name: "Open it in Brevo" }).getAttribute("href")).toContain("/501");
    expect(screen.queryByRole("button", { name: "Create the Brevo draft" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Update the Brevo draft" }));
    expect(await screen.findByText("This updates the DRAFT in Brevo with the latest package. Nothing is sent.")).toBeTruthy();
  });

  it("says why it cannot be made yet and disables the button", () => {
    show(brevo({ can_create: false, reason: "Set the Brevo list for this newsletter first." }));
    expect(screen.getByText("Set the Brevo list for this newsletter first.")).toBeTruthy();
    expect((screen.getByRole("button", { name: "Create the Brevo draft" }) as HTMLButtonElement).disabled).toBe(true);
  });

  it("a refusal from the server is said in its own words and nothing is claimed", async () => {
    api.fetch.mockRejectedValue(new Error("That campaign is no longer a draft in Brevo (sent), so nothing was changed. Edit it in Brevo."));
    show(brevo());
    fireEvent.click(screen.getByRole("button", { name: "Create the Brevo draft" }));
    fireEvent.click(last(await screen.findAllByRole("button", { name: "Create the Brevo draft" })));
    await waitFor(() => expect(toast.error).toHaveBeenCalledWith(expect.stringContaining("no longer a draft in Brevo (sent)")));
    expect(toast.success).not.toHaveBeenCalled();
  });
});
