import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import { LeadNudges } from "./LeadNudges";

const api = vi.hoisted(() => ({ nudges: vi.fn() }));
vi.mock("@/shared/api/generated/intake/intake", () => ({ useMyNudges: () => ({ data: api.nudges() }) }));

describe("Marketing lead nudges on Review & send", () => {
  it("shows each open nudge at the top with links that open in a new tab", () => {
    api.nudges.mockReturnValue({ nudges: [{ id: "n1", title: "New marketing lead: Wes Known from Shown Co also came in as a marketing lead", description: "You are told because you are the account's AE.", created_at: "2026-11-19T10:00:00Z", prospect_id: "p1", account_id: "a1", lead_email: "wes@shown.example" }] });
    render(<MemoryRouter><LeadNudges /></MemoryRouter>);
    expect(screen.getByText(/Wes Known from Shown Co also came in/)).toBeTruthy();
    expect(screen.getAllByRole("link").map((l) => [l.getAttribute("href"), l.getAttribute("target")])).toEqual([["/prospects/p1", "_blank"], ["/accounts/a1", "_blank"], ["/marketing-inbound?status=duplicate&q=wes%40shown.example", "_blank"]]);
  });

  it("shows nothing when there are none", () => {
    api.nudges.mockReturnValue({ nudges: [] });
    const view = render(<MemoryRouter><LeadNudges /></MemoryRouter>);
    expect(view.container.textContent).toBe("");
  });
});
