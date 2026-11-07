import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import { AccountPicker } from "./AccountPicker";

vi.mock("@/shared/api/generated/accounts/accounts", () => ({
  useListAccounts: () => ({ data: { items: [{ id: "s1", name: "Teamwork.com", domain: "teamwork.com", lead_origin: null }] } }),
}));
vi.mock("@/shared/api/generated/partner-accounts/partner-accounts", () => ({
  useListPartnerAccounts: () => ({ data: { items: [{ id: "p1", name: "CDW", domain: "cdw.com", ae: { id: "ae1", name: "Shahruk" }, sdr: null }] } }),
}));

describe("AccountPicker", () => {
  it("lists Partnerships accounts, with their partner owner, in Partnerships and Sales accounts otherwise", async () => {
    const onChange = vi.fn();
    const partner = render(
      <MemoryRouter>
        <AccountPicker value={null} onChange={onChange} partner />
      </MemoryRouter>,
    );
    await userEvent.click(screen.getByRole("button", { name: /Pick an account/ }));
    expect(screen.queryByText("Teamwork.com")).toBeNull();
    await userEvent.click(screen.getByText("CDW"));
    expect(onChange).toHaveBeenCalledWith(expect.objectContaining({ id: "p1", partner_ae_id: "ae1", partner_sdr_id: null }));
    partner.unmount();
    // With no flag it follows the page: a Partnerships page offers Partnerships' accounts.
    const onPage = render(
      <MemoryRouter initialEntries={["/partners/prospects"]}>
        <AccountPicker value={null} onChange={onChange} />
      </MemoryRouter>,
    );
    await userEvent.click(screen.getByRole("button", { name: /Pick an account/ }));
    expect(screen.getByText("CDW")).toBeInTheDocument();
    onPage.unmount();
    render(
      <MemoryRouter initialEntries={["/prospects"]}>
        <AccountPicker value={null} onChange={onChange} />
      </MemoryRouter>,
    );
    await userEvent.click(screen.getByRole("button", { name: /Pick an account/ }));
    expect(screen.getByText("Teamwork.com")).toBeInTheDocument();
    expect(screen.queryByText("CDW")).toBeNull();
  });
});
