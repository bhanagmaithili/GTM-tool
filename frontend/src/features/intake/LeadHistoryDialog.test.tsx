import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import type { InboundLead } from "@/shared/api/generated/model";
import { LeadHistoryDialog } from "./LeadHistoryDialog";

const api = vi.hoisted(() => ({ history: vi.fn() }));
vi.mock("@/shared/api/generated/intake/intake", () => ({ useGetLeadHistory: () => api.history() }));
vi.mock("@/features/marketing/leadscoring/PushedNotice", () => ({ PushedNotice: () => null }));  // its own test covers it

const lead = { id: "l1", first_name: "Cy", last_name: "Foe", email: "cy@x.example", status: "pending" } as InboundLead;

describe("LeadHistoryDialog", () => {
  it("lists what happened to the lead in the order the server gave, with who or which agent did it", () => {
    api.history.mockReturnValue({
      isLoading: false,
      data: [
        { id: "1", at: "2026-11-14T05:00:00Z", kind: "arrived", summary: "Arrived from the form Demo", by: null, agent: null, detail: {} },
        { id: "2", at: "2026-11-14T05:01:00Z", kind: "not_a_fit", summary: "Not a fit: Student", by: null, agent: "Qualification agent", detail: {} },
      ],
    });
    render(<LeadHistoryDialog lead={lead} onClose={vi.fn()} />);
    const items = screen.getAllByRole("listitem").map((node) => node.textContent ?? "");
    expect(items[0]).toContain("Arrived from the form Demo");
    expect(items[1]).toContain("Not a fit: Student");
    expect(items[1]).toContain("Qualification agent");
  });

  it("shows the lead's attribution when present", () => {
    api.history.mockReturnValue({ isLoading: false, data: [] });
    const tagged = { ...lead, attribution: { utm_source: "linkedin", campaign: "Q4 launch" } } as InboundLead;
    render(<LeadHistoryDialog lead={tagged} onClose={vi.fn()} />);
    expect(screen.getByText("linkedin")).toBeTruthy();
    expect(screen.getByText("Q4 launch")).toBeTruthy();
  });

  it("shows the ad platform's click ID next to where the lead came from", () => {
    api.history.mockReturnValue({ isLoading: false, data: [] });
    const clicked = { ...lead, attribution: { utm_source: "google", gclid: "Cj0KCQ-AbC", li_fat_id: "9f3a" } } as InboundLead;
    render(<LeadHistoryDialog lead={clicked} onClose={vi.fn()} />);
    expect(screen.getByText("Google click ID")).toBeTruthy();
    expect(screen.getByText("Cj0KCQ-AbC")).toBeTruthy();
    expect(screen.getByText("LinkedIn click ID")).toBeTruthy();
    expect(screen.getByText("9f3a")).toBeTruthy();
  });

  it("shows the channel the CRM placed the lead in", () => {
    api.history.mockReturnValue({ isLoading: false, data: [] });
    const placed = { ...lead, attribution: { gclid: "Cj0KCQ-AbC", touch_channel: "Google Ads", touch_group: "Paid" } } as InboundLead;
    render(<LeadHistoryDialog lead={placed} onClose={vi.fn()} />);
    expect(screen.getByText("Channel")).toBeTruthy();
    expect(screen.getByText("Google Ads · Paid")).toBeTruthy();
  });

  it("says history starts from now when a lead has none", () => {
    api.history.mockReturnValue({ isLoading: false, data: [] });
    render(<LeadHistoryDialog lead={lead} onClose={vi.fn()} />);
    expect(screen.getByText(/History starts with leads that arrive from now on/)).toBeTruthy();
  });
});
