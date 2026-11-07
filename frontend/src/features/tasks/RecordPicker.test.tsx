import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import { RecordPicker } from "./RecordPicker";

vi.mock("@/shared/api/generated/deals/deals", () => ({
  useListDeals: () => ({ data: { items: [{ id: "d1", name: "Acme – Beacon", stage: "new_stage_18", account: null }] } }),
  useGetDealOptions: () => ({ data: { stages: [{ id: "new_stage_18", label: "Marketing Lead (MQL)" }] } }),
}));
vi.mock("@/shared/api/generated/prospects/prospects", () => ({ useListProspects: () => ({ data: undefined }) }));
vi.mock("@/shared/api/generated/accounts/accounts", () => ({ useListAccounts: () => ({ data: undefined }) }));
vi.mock("@/shared/api/generated/partner-accounts/partner-accounts", () => ({ useListPartnerAccounts: () => ({ data: undefined }) }));

describe("RecordPicker", () => {
  it("names an account's deals by the pipeline's stage labels, not their ids", async () => {
    render(
      <MemoryRouter>
        <RecordPicker value={null} onChange={vi.fn()} types={["deal"]} accountId="a1" placeholder="Pick a deal" />
      </MemoryRouter>,
    );
    await userEvent.click(screen.getByRole("button", { name: /Pick a deal/ }));

    expect(await screen.findByText("Acme – Beacon")).toBeInTheDocument();
    expect(screen.getByText("Marketing Lead (MQL)")).toBeInTheDocument();
    expect(screen.queryByText("new_stage_18")).not.toBeInTheDocument();
  });
});
