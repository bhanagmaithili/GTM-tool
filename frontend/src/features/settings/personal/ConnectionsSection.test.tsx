import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { MeRead, MyMailboxes, WatchtowerCard } from "@/shared/api/generated/model";
import type { PersonalSync } from "@/shared/api/legacyIntegrations";
import { toast, TooltipProvider } from "@/shared/ui";
import { ConnectionsSection } from "./ConnectionsSection";
import { connectors, nextStep } from "./connections";
import { oldExtensionToo, watchtowerConnector } from "./watchtower";

const status = vi.hoisted(() => ({ current: null as PersonalSync | null }));
const personalSync = vi.hoisted(() => vi.fn(async () => status.current));
const syncPersonalNow = vi.hoisted(() => vi.fn(async () => ({ status: "queued", email_address: "ana@beacon.li" })));
vi.mock("@/shared/api/legacyIntegrations", () => ({ personalSync, syncPersonalNow, personalConnectUrl: vi.fn() }));
vi.mock("@/shared/api/generated/mailboxes/mailboxes", () => ({
  useGetMyMailboxes: () => ({ isLoading: false, data: { state: "ok", mailboxes: [] } satisfies MyMailboxes }),
}));
vi.mock("@/shared/lib/push", () => ({ listPushDevices: async () => [], getSubscriptionState: vi.fn(), enablePush: vi.fn(), disablePush: vi.fn() }));
vi.mock("./MyCallingCard", () => ({ MyCallingCard: () => null }));
vi.mock("@/features/settings/mailboxes/NeverLogCard", () => ({ NeverLogCard: () => null }));
// Cards under the connectors that this file doesn't test: left real, they pull their own queries and a large import graph in, which is what made the
// userEvent tests cross the 5 second limit when the machine was busy.
vi.mock("@/features/settings/watchtower/CatchUpCard", () => ({ CatchUpCard: () => null }));
vi.mock("@/features/settings/watchtower/LinkedInHistoryCard", () => ({ LinkedInHistoryCard: () => null }));
vi.mock("./MyTimeZoneCard", () => ({ MyTimeZoneCard: () => null }));
const watchtower = vi.hoisted(() => ({ current: undefined as WatchtowerCard | undefined }));
vi.mock("@/shared/api/generated/linkedin-send/linkedin-send", () => ({
  useGetMyWatchtowerCard: () => ({ data: watchtower.current }),
  reportWatchtowerDownloadTrouble: vi.fn(),
}));
vi.mock("@/features/training/TrainingProvider", () => ({ useTraining: () => ({ active: false, starting: false, run: vi.fn() }) }));

const DOWNLOAD = "https://drive.google.com/uc?export=download&id=adminfile";
function card(change: Partial<WatchtowerCard> = {}): WatchtowerCard {
  return {
    state: "running", version: "0.3.4", min_version: "0.3.4", checked_in_at: "2026-11-03T18:00:00Z", hours: "8 am to 6 pm US Eastern", connects_today: 3, connect_cap: 15,
    off_reason: null, download_url: DOWNLOAD, latest_version: "0.3.4", whats_new: null, update_available: false, salesnav: null, ...change,
  };
}
vi.mock("@/shared/ui", async (original) => ({ ...(await original<typeof import("@/shared/ui")>()), toast: { success: vi.fn(), error: vi.fn() } }));

const ME: MeRead = { id: "u1", email: "ana@beacon.li", name: "Ana", role: "sdr", is_admin: false, impersonated_by: null, capabilities: [], flags: [] };
const HEALTHY: PersonalSync = { connected: true, email_address: "ana@beacon.li", backfill_completed: true, has_calendar_scope: true, has_send_scope: true, last_sync_epoch: 1_700_000_000 };

function renderSection() {
  const client = new QueryClient();
  render(
    <QueryClientProvider client={client}>
      <TooltipProvider>
        <ConnectionsSection me={ME} canEdit />
      </TooltipProvider>
    </QueryClientProvider>,
  );
  return client;
}

// These tests click through real components with userEvent, which is slow when the machine is loaded: allow for it instead of racing the default 5 s.
const SLOW = 30_000;

describe("connections", () => {
  it("say what each one needs, and send everything Google covers through one sign-in", () => {
    const none = connectors({ sync: { connected: false, backfill_completed: false }, mailboxes: undefined, phones: 0, watchtower: card({ state: "not_installed", download_url: null }) });
    expect(none.map((c) => [c.key, c.label])).toEqual([["google", "Not connected"], ["calendar", "Comes with Google"], ["send", "Comes with Google"], ["phone", "Not set up"], ["watchtower", "Not installed"]]);
    expect(nextStep(none)?.action).toEqual({ label: "Connect Google", kind: "google" });
    const noSend = connectors({ sync: { ...HEALTHY, has_send_scope: false }, mailboxes: undefined, phones: 1, watchtower: card() });
    expect(nextStep(noSend)).toMatchObject({ key: "send", action: { label: "Allow sending", kind: "google" } });
    expect(connectors({ sync: HEALTHY, mailboxes: { state: "attention", mailboxes: [] }, phones: 1, watchtower: undefined })[0]).toMatchObject({ label: "A mailbox needs you", ready: false });
    // A mailbox left unsynced on purpose is a choice, not a fault: no warning, nothing to reconnect.
    const kept = connectors({ sync: { ...HEALTHY, connected: true }, mailboxes: { state: "ok", mailboxes: [], kept_private: true }, phones: 1, watchtower: undefined })[0];
    expect(kept).toMatchObject({ label: "Not synced: your mailbox is kept private (your choice)", tone: "gray", ready: true });
    expect(kept.action).toBeUndefined();
  });

  it("read Watchtower's state from the server, with Download right on the card", () => {
    expect(watchtowerConnector(card())).toMatchObject({ title: "Watchtower (Chrome extension)", label: "Running", tone: "green", ready: true });
    expect(watchtowerConnector(card({ state: "not_installed" })).action).toEqual({ label: "Download Watchtower", short: "Download", kind: "download", href: DOWNLOAD });
    expect(watchtowerConnector(card({ state: "update_needed", download_url: null }))).toMatchObject({ label: "Update needed", tone: "amber", action: { label: "How to update", kind: "details" } });
    expect(watchtowerConnector(card({ state: "not_running" }))).toMatchObject({ label: "Not running", tone: "amber", ready: false });
    expect(watchtowerConnector(card({ update_available: true, latest_version: "0.3.5" })).action).toMatchObject({ label: "Download Watchtower 0.3.5", short: "Download 0.3.5", kind: "download" });
    expect(watchtowerConnector(card()).does).not.toMatch(/company websites/);
    expect(oldExtensionToo("2.1.0", card())).toBe(true);
    expect(oldExtensionToo("0.3.4", card())).toBe(false);
  });

  it("show an SDR the Watchtower card with Download from the admin's link, or say there isn't one", async () => {
    status.current = HEALTHY;
    watchtower.current = card({ state: "not_installed", checked_in_at: null, version: null });
    renderSection();
    expect(await screen.findByText("Watchtower (Chrome extension)")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Download Watchtower/ })).toBeInTheDocument();  // On the card itself.
    await userEvent.click(screen.getByRole("button", { name: "Show Watchtower (Chrome extension) details" }));
    const downloads = screen.getAllByRole("link", { name: /Download Watchtower/ });
    expect(downloads).toHaveLength(2);
    expect(downloads.every((link) => link.getAttribute("href") === DOWNLOAD)).toBe(true);
    expect(screen.getByText(/Load unpacked/)).toBeInTheDocument();
    expect(screen.queryByText(/company websites/)).toBeNull();
  }, SLOW);

  it("say so when an admin hasn't set a download link", async () => {
    status.current = HEALTHY;
    watchtower.current = card({ state: "not_installed", download_url: null, checked_in_at: null, version: null });
    renderSection();
    await userEvent.click(await screen.findByRole("button", { name: "Show Watchtower (Chrome extension) details" }));
    expect(screen.getByText("No download link yet. Ask an admin.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "How to install" })).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /Download Watchtower/ })).toBeNull();
  }, SLOW);

  it("open on the first thing to fix, and Sync now waits for the run it asked for", async () => {
    status.current = { ...HEALTHY, has_send_scope: false, last_error: "3 message(s) failed this run" };
    const client = renderSection();
    expect(await screen.findByText(/2 of 5 ready\. Next: Allow sending\./)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Hide Send from the CRM details" })).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "Show Gmail details" }));
    await userEvent.click(screen.getByRole("button", { name: /Sync now/ }));
    expect(syncPersonalNow).toHaveBeenCalledTimes(1);
    expect(toast.error).not.toHaveBeenCalled();
    expect(screen.getByRole("button", { name: /Syncing/ })).toBeDisabled();

    status.current = { ...status.current, last_sync_epoch: Math.ceil(Date.now() / 1000) + 5, last_error: undefined };
    await act(() => client.invalidateQueries({ queryKey: ["settings-personal-sync"] }));
    await waitFor(() => expect(toast.success).toHaveBeenCalledWith("Sync finished", expect.anything()));
    expect(toast.error).not.toHaveBeenCalled();
  }, SLOW);

  beforeEach(() => vi.clearAllMocks());
});
