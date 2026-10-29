import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { MeRead, MyMailboxes } from "@/shared/api/generated/model";
import type { PersonalSync } from "@/shared/api/legacyIntegrations";
import { toast, TooltipProvider } from "@/shared/ui";
import { ConnectionsSection } from "./ConnectionsSection";
import { connectors, nextStep } from "./connections";

const status = vi.hoisted(() => ({ current: null as PersonalSync | null }));
const personalSync = vi.hoisted(() => vi.fn(async () => status.current));
const syncPersonalNow = vi.hoisted(() => vi.fn(async () => ({ status: "queued", email_address: "ana@beacon.li" })));
vi.mock("@/shared/api/legacyIntegrations", () => ({ personalSync, syncPersonalNow, personalConnectUrl: vi.fn() }));
vi.mock("@/shared/api/generated/mailboxes/mailboxes", () => ({
  useGetMyMailboxes: () => ({ isLoading: false, data: { state: "ok", mailboxes: [] } satisfies MyMailboxes }),
}));
vi.mock("@/shared/lib/push", () => ({ listPushDevices: async () => [], getSubscriptionState: vi.fn(), enablePush: vi.fn(), disablePush: vi.fn() }));
vi.mock("@/features/settings/mailboxes/NeverLogCard", () => ({ NeverLogCard: () => null }));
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

describe("connections", () => {
  it("say what each one needs, and send everything Google covers through one sign-in", () => {
    const none = connectors({ sync: { connected: false, backfill_completed: false }, mailboxes: undefined, phones: 0, extension: null });
    expect(none.map((c) => [c.key, c.label])).toEqual([["google", "Not connected"], ["calendar", "Comes with Google"], ["send", "Comes with Google"], ["phone", "Not set up"], ["extension", "Not installed"]]);
    expect(nextStep(none)?.action).toEqual({ label: "Connect Google", kind: "google" });
    const noSend = connectors({ sync: { ...HEALTHY, has_send_scope: false }, mailboxes: undefined, phones: 1, extension: "0.1.0" });
    expect(nextStep(noSend)).toMatchObject({ key: "send", action: { label: "Allow sending", kind: "google" } });
    expect(connectors({ sync: HEALTHY, mailboxes: { state: "attention", mailboxes: [] }, phones: 1, extension: null })[0]).toMatchObject({ label: "A mailbox needs you", ready: false });
  });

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
  });

  beforeEach(() => vi.clearAllMocks());
});
