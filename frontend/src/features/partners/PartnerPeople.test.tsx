import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import { TooltipProvider } from "@/shared/ui";
import { PartnerPeople } from "./PartnerPeople";

const people = [
  { id: "p1", name: "Priya Lee", title: "Head of SAP", status: "ready", linkedin_status: null, last_contact_at: null, linkedin_url: "https://www.linkedin.com/in/priya", email: "priya@devsinc.example", email_status: "valid", email_grade: "A", email_sendable: true, phone: "+15550100", phone_type: "mobile", phone_status: "unknown", do_not_contact: false, timezone: null, timezone_source: null },
  { id: "p2", name: "Omar Khan", title: null, status: "ready", linkedin_status: null, last_contact_at: null, linkedin_url: null, email: null, email_status: "unknown", phone: null, do_not_contact: true },
];
vi.mock("@/shared/api/generated/partner-accounts/partner-accounts", () => ({
  usePartnerAccountPeople: () => ({ data: people, isLoading: false }),
  usePartnerAccountActivity: () => ({ data: [], isLoading: false }),
}));
const timeline = { rows: [{ prospect_id: "p1", campaigns: [{ enrollment_id: "e1", sequence_id: "s1", name: "Partner outreach", rep: "Pat Partner", status: "In progress", step: 2, of: 6, done: 1, here: true }] }] };
vi.mock("@/shared/api/generated/timeline/timeline", () => ({ useGetCampaignTimeline: () => ({ data: timeline }) }));
vi.mock("@/shared/session/me", () => ({ useMe: () => ({ data: { id: "u1", role: "ae", is_admin: false, view_only: false } }) }));
vi.mock("@/features/reach/reach", () => ({ useReach: () => ({ email: vi.fn(), call: vi.fn() }) }));

describe("the partner account People card", () => {
  it("shows the LinkedIn profile link and the email and phone icons, and stops at Do not contact", () => {
    render(<MemoryRouter><TooltipProvider><PartnerPeople companyId="c1" /></TooltipProvider></MemoryRouter>);
    expect(screen.getByRole("link", { name: "Open LinkedIn profile" })).toHaveAttribute("href", "https://www.linkedin.com/in/priya");
    expect(screen.getByRole("button", { name: /^Email: Grade A/ })).toBeTruthy();
    expect(screen.getByRole("button", { name: /^Phone: mobile/ })).toBeTruthy();
    expect(screen.getByText("Do not contact")).toBeTruthy();
    expect(screen.getAllByRole("link", { name: /Priya Lee|Omar Khan/ }).map((a) => a.getAttribute("href"))).toEqual(["/partners/prospects/p1", "/partners/prospects/p2"]);
  });

  it("says which campaign each person is in and how far along, as Sales' People tab does", () => {
    render(
      <MemoryRouter>
        <TooltipProvider>
          <PartnerPeople companyId="c1" />
        </TooltipProvider>
      </MemoryRouter>,
    );
    expect(screen.getByRole("link", { name: "Partner outreach" })).toHaveAttribute("href", "/sequences/s1");
    expect(screen.getByText(/step 2 of 6 · 1 done · Pat Partner/)).toBeInTheDocument();
  });
});
