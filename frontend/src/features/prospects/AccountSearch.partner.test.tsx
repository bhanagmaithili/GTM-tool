import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import { AccountSearch } from "./AccountSearch";

vi.mock("@/shared/session/me", () => ({ useMe: () => ({ data: { id: "me", role: "admin", is_admin: true, capabilities: [] } }) }));
vi.mock("@/shared/api/generated/accounts/accounts", () => ({
  useListAccounts: () => ({ isLoading: false, data: { items: [{ id: "s1", name: "Teamwork.com", domain: "teamwork.com", prospect_count: 3, domain_unresolved: false }] } }),
}));
vi.mock("@/shared/api/generated/partner-accounts/partner-accounts", () => ({
  useListPartnerAccounts: () => ({ isLoading: false, data: { items: [{ id: "p1", name: "CDW", domain: "cdw.com" }] } }),
}));

function at(path: string) {
  render(
    <MemoryRouter initialEntries={[path]}>
      <AccountSearch onPick={vi.fn()} />
    </MemoryRouter>,
  );
}

describe("AccountSearch", () => {
  it("lists Partnerships' accounts in Partnerships and the Sales ones otherwise", () => {
    at("/partners/prospects");
    expect(screen.getByText("CDW")).toBeInTheDocument();
    expect(screen.queryByText("Teamwork.com")).toBeNull();
  });

  it("lists Sales accounts on a Sales page", () => {
    at("/prospects");
    expect(screen.getByText("Teamwork.com")).toBeInTheDocument();
    expect(screen.queryByText("CDW")).toBeNull();
  });
});
