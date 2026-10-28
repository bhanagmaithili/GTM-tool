import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { MeRead } from "@/shared/api/generated/model";
import type { PersonalSync } from "@/shared/api/legacyIntegrations";
import { toast, TooltipProvider } from "@/shared/ui";
import { EmailSection } from "./EmailSection";

const status = vi.hoisted(() => ({ current: null as PersonalSync | null }));
const personalSync = vi.hoisted(() => vi.fn(async () => status.current));
const syncPersonalNow = vi.hoisted(() => vi.fn(async () => ({ status: "queued", email_address: "ana@beacon.li" })));
vi.mock("@/shared/api/legacyIntegrations", () => ({ personalSync, syncPersonalNow, personalConnectUrl: vi.fn() }));
vi.mock("@/features/settings/mailboxes/MyMailboxesCard", () => ({ MyMailboxesCard: () => null }));
vi.mock("@/features/settings/mailboxes/NeverLogCard", () => ({ NeverLogCard: () => null }));
vi.mock("@/shared/ui", async (original) => ({ ...(await original<typeof import("@/shared/ui")>()), toast: { success: vi.fn(), error: vi.fn() } }));

const ME: MeRead = { id: "u1", email: "ana@beacon.li", name: "Ana", role: "sdr", is_admin: false, impersonated_by: null, capabilities: [], flags: [] };
// An earlier run left a few messages behind; they're retried on the next runs.
const EARLIER: PersonalSync = {
  connected: true, email_address: "ana@beacon.li", backfill_completed: true, has_calendar_scope: true, last_sync_epoch: 1_700_000_000,
  last_error: "3 message(s) failed this run",
};

describe("Sync now", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    status.current = EARLIER;
  });

  it("waits for the sync it asked for instead of reporting an earlier run's problem straight away", async () => {
    const client = new QueryClient();
    render(
      <QueryClientProvider client={client}>
        <TooltipProvider>
          <EmailSection me={ME} canEdit />
        </TooltipProvider>
      </QueryClientProvider>,
    );

    await userEvent.click(await screen.findByRole("button", { name: /Sync now/ }));

    expect(syncPersonalNow).toHaveBeenCalledTimes(1);
    expect(toast.error).not.toHaveBeenCalled();
    expect(screen.getByRole("button", { name: /Syncing/ })).toBeDisabled();

    // The run it asked for finishes cleanly; the next check says so.
    status.current = { ...EARLIER, last_sync_epoch: Math.ceil(Date.now() / 1000) + 5, last_error: undefined };
    await act(() => client.invalidateQueries({ queryKey: ["settings-personal-sync"] }));

    await waitFor(() => expect(toast.success).toHaveBeenCalledWith("Sync finished", expect.anything()));
    expect(toast.error).not.toHaveBeenCalled();
    expect(screen.getByRole("button", { name: /Sync now/ })).toBeEnabled();
  });
});
