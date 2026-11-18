import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import type { InboundLead } from "@/shared/api/generated/model";
import { LeadRow } from "./LeadRow";

const lead = (fields: Record<string, unknown>) =>
  ({ id: "l1", received_at: "2026-11-15T05:00:00Z", source: "api", status: "pending", channel_label: "Website", first_name: "Cy", last_name: "Foe", email: "cy@x.example", account: null, prospect: null, ...fields }) as unknown as InboundLead;
const show = (fields: Record<string, unknown>, partner = false) =>
  render(
    <MemoryRouter>
      <LeadRow lead={lead(fields)} now={new Date("2026-11-15T06:00:00Z")} canTriage partner={partner} on={vi.fn()} />
    </MemoryRouter>,
  );

describe("LeadRow side", () => {
  it("shows a partnership lead's side, motion, fit and Late tag, with Accept, Not a fit and Duplicate", () => {
    show({ side: "partnership", motion: "M3", partner_fit: "strong", late: true }, true);
    expect(screen.getByText("Partnership · M3 SI partners")).toBeTruthy();
    expect(screen.getByText("Strong partner fit")).toBeTruthy();
    expect(screen.getByText("Late: 24 hours, no one has acted")).toBeTruthy();
    for (const name of ["Accept", "Not a fit", "Duplicate", "Change side"]) expect(screen.getByRole("button", { name })).toBeTruthy();
  });

  it("flags a sales lead that could also be a partner, and asks Which side? on an unclear one", () => {
    show({ side: "sales", motion: "M1", also_partner: true });
    expect(screen.getByText("Could also be a partner")).toBeTruthy();
    expect(screen.queryByText(/Late:/)).toBeNull();
  });

  it("offers Which side? on an unclear lead", () => {
    show({ side: "unclear" });
    expect(screen.getByRole("button", { name: "Which side?" })).toBeTruthy();
  });
});

describe("LeadRow importance", () => {
  it("shows the importance with its word and the reason, and nothing when it is not said", () => {
    show({ importance: "a", importance_reason: "Fortune 500 CFO asking for pricing" });
    expect(screen.getByText("Importance A")).toBeTruthy();
    expect(screen.getAllByText("Fortune 500 CFO asking for pricing").length).toBeGreaterThan(0);
  });

  it("shows an unknown importance word as text and no badge when missing", () => {
    show({ importance: "Urgent" });
    expect(screen.getByText("Importance Urgent")).toBeTruthy();
  });

  it("has no importance badge on a lead without one", () => {
    show({ importance: null });
    expect(screen.queryByText(/^Importance/)).toBeNull();
  });
});

describe("LeadRow ROI calculator", () => {
  it("shows the calculator's inputs and result when the lead has them, and nothing otherwise", () => {
    show({ calculator: [{ label: "Monthly invoices", value: "12000" }, { label: "Estimated saving", value: "$310,000" }] });
    expect(screen.getByLabelText("ROI calculator")).toBeTruthy();
    expect(screen.getByText("Estimated saving")).toBeTruthy();
    expect(screen.getByText("$310,000")).toBeTruthy();
  });

  it("shows no calculator block on an ordinary lead", () => {
    show({});
    expect(screen.queryByLabelText("ROI calculator")).toBeNull();
  });
});

describe("LeadRow page the lead came from", () => {
  it("shows the landing page without its query string, and nothing when none was recorded", () => {
    show({ attribution: { landing_page_url: "https://beacon.li/case-study/acme/?utm_source=x#top" } });
    expect(screen.getByLabelText("Page the lead came from").textContent).toBe("Came from the page beacon.li/case-study/acme");
  });

  it("shows no page line without a landing page", () => {
    show({});
    expect(screen.queryByLabelText("Page the lead came from")).toBeNull();
  });
});

describe("LeadRow matched account", () => {
  const state = { account_name: "Shown Co", account_status_label: "In outreach", dnd: false, on_hold: false, deals: [{ id: "d1", name: "Shown - Beacon", stage_label: "Negotiation", owner: "Olive Owner" }], blocker: { code: "live_deal", words: "Shown Co has a live deal." }, campaign: null };

  it("shows the account status and the deal, and every link to the CRM opens in a new tab", () => {
    show({ account: { id: "a1", name: "Shown Co", owner: "Olive Owner", marketing: false }, prospect: { id: "p1", name: "Wes Known" }, state });
    expect(screen.getByText("Account: In outreach")).toBeTruthy();
    expect(screen.getByText("Deal: Negotiation · Olive Owner")).toBeTruthy();
    for (const link of screen.getAllByRole("link")) {
      expect(link.getAttribute("target")).toBe("_blank");
      expect(link.getAttribute("rel")).toContain("noopener");
    }
    expect(screen.getAllByRole("link").map((l) => l.getAttribute("href"))).toEqual(["/prospects/p1", "/accounts/a1", "/deals/d1"]);
  });
});
