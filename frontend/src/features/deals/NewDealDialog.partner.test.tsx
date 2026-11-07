import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import type { DealOptions, MeRead, TeamMember } from "@/shared/api/generated/model";
import { TooltipProvider } from "@/shared/ui";
import { NewDealDialog } from "./NewDealDialog";

// The picker is its own component: here it just picks one account, which carries a partner owner and has a Sales owner behind it.
vi.mock("@/features/accounts/AccountPicker", () => ({
  AccountPicker: ({ onChange }: { onChange: (account: unknown) => void }) => (
    <button onClick={() => onChange({ id: "acct", name: "Mako", partner_ae_id: "partner-ae", partner_sdr_id: null })}>pick Mako</button>
  ),
}));
vi.mock("@/shared/api/generated/accounts/accounts", async (original) => ({
  ...(await original<typeof import("@/shared/api/generated/accounts/accounts")>()),
  useGetAccount: () => ({ data: { id: "acct", owner: { id: "sales-ae" }, sdr: { id: "sales-sdr" } } }),
}));
vi.mock("./useRefreshDeals", () => ({ useRefreshDeals: () => vi.fn() }));

const team = [
  { id: "sales-ae", name: "Sales Ae", role: "ae" },
  { id: "partner-ae", name: "Partner Ae", role: "ae" },
  { id: "sales-sdr", name: "Sales Sdr", role: "sdr" },
] as unknown as TeamMember[];
const options = { stages: [{ id: "x", label: "Identified", color: "blue", group: "active" }], priorities: [], geographies: [], meeting_with: [], meeting_from: [], sources: [], marketing_sources: [], events: [] } as unknown as DealOptions;

async function pickMako(path: string) {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter initialEntries={[path]}>
        <TooltipProvider>
          <NewDealDialog open onOpenChange={() => {}} options={options} team={team} me={{ id: "me", role: "admin" } as unknown as MeRead} />
        </TooltipProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  );
  await userEvent.click(screen.getByText("pick Mako"));
  return screen.getByLabelText("AE") as HTMLSelectElement;
}

describe("the new deal dialog's owners", () => {
  it("starts a Partnerships deal with the account's partner AE and no Sales owner", async () => {
    const ae = await pickMako("/partners/deals");
    expect(ae.value).toBe("partner-ae");
    expect((screen.getByLabelText("SDR") as HTMLSelectElement).value).toBe("");
  });

  it("starts a Sales deal with the account's Sales owners, as before", async () => {
    const ae = await pickMako("/deals");
    expect(ae.value).toBe("sales-ae");
    expect((screen.getByLabelText("SDR") as HTMLSelectElement).value).toBe("sales-sdr");
  });
});
