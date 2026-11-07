import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import { RecordPicker } from "./RecordPicker";

vi.mock("@/shared/api/generated/deals/deals", () => ({ useListDeals: () => ({ data: undefined }), useGetDealOptions: () => ({ data: undefined }) }));
vi.mock("@/shared/api/generated/prospects/prospects", () => ({ useListProspects: () => ({ data: undefined }) }));
vi.mock("@/shared/api/generated/accounts/accounts", () => ({ useListAccounts: () => ({ data: { items: [{ id: "s1", name: "Teamwork.com", domain: "teamwork.com" }] } }) }));
vi.mock("@/shared/api/generated/partner-accounts/partner-accounts", () => ({
  useListPartnerAccounts: () => ({ data: { items: [{ id: "p1", name: "CDW", domain: "cdw.com" }] } }),
}));

async function search(path: string) {
  render(
    <MemoryRouter initialEntries={[path]}>
      <RecordPicker value={null} onChange={vi.fn()} types={["company"]} placeholder="Pick an account" />
    </MemoryRouter>,
  );
  await userEvent.click(screen.getByRole("button", { name: /Pick an account/ }));
  await userEvent.type(screen.getByLabelText("Search records"), "cd");
}

describe("RecordPicker accounts", () => {
  it("offers Partnerships' accounts on a Partnerships page", async () => {
    await search("/partners/tasks");
    expect(await screen.findByText("CDW")).toBeInTheDocument();
    expect(screen.queryByText("Teamwork.com")).toBeNull();
  });

  it("offers the Sales accounts on a Sales page, as before", async () => {
    await search("/tasks");
    expect(await screen.findByText("Teamwork.com")).toBeInTheDocument();
    expect(screen.queryByText("CDW")).toBeNull();
  });
});
