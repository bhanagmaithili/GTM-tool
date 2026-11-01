import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { AgentResearch, MeetingDetail } from "@/shared/api/generated/model";
import { TooltipProvider } from "@/shared/ui";
import { MeetingResearch } from "./MeetingResearch";

const api = vi.hoisted(() => ({ found: null as unknown }));
vi.mock("@/shared/api/generated/meetings/meetings", () => ({ useGetMeetingAgentResearch: () => ({ data: api.found, isLoading: false, error: null }) }));

const empty: AgentResearch = { research: {}, motion: null, package: null, personas: [], signals: [], events: [] };
const meeting = (fields: Partial<MeetingDetail> = {}) => ({ id: "m1", account: { id: "a1", name: "Acme" }, research: null, account_research: null, ...fields }) as unknown as MeetingDetail;

function show(m: MeetingDetail) {
  render(
    <MemoryRouter>
      <TooltipProvider>
        <MeetingResearch meeting={m} />
      </TooltipProvider>
    </MemoryRouter>,
  );
}

describe("the meeting's Research tab", () => {
  beforeEach(() => {
    api.found = empty;
  });

  it("leads with what the agents found", () => {
    api.found = {
      ...empty, motion: "M1", package: "Implementation", personas: ["VP PS", { title: "CTO" }],
      research: { verdict: "Target", tier: "A", icp_fit: 8, intent: 6, icp_why: "Services heavy.", intent_why: "Hiring PS leads.", key_signals: ["Opened a delivery org", { detail: "New CIO" }] },
      signals: [{ type: "hiring", detail: "Hiring a VP of Delivery", polarity: "positive", date: "2026-10-20", source_url: "https://acme.example/jobs" }, { type: "ma", detail: "Being acquired", polarity: "negative", source_url: "javascript:alert(1)" }],
      events: [{ name: "Dreamforce", role: "Sponsor", date: "2026-11-10T00:00:00Z", source_url: null }],
    }; // prettier-ignore
    show(meeting());
    for (const said of ["Target", "Tier A", "ICP fit 8/10", "Intent 6/10", "Services heavy.", "Hiring PS leads.", "Opened a delivery org", "New CIO", "VP PS, CTO", "Negative signal", "Dreamforce"]) expect(screen.getByText(said)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Hiring a VP of Delivery" })).toHaveAttribute("href", "https://acme.example/jobs");
    expect(screen.queryByRole("link", { name: "Being acquired" })).not.toBeInTheDocument();
  });

  it("says so when the agents have found nothing, and offers nothing that spends", () => {
    show(meeting());
    expect(screen.getByText("Nothing from the agents yet")).toBeInTheDocument();
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
  });

  it("keeps older research folded away, without Hunter's people", () => {
    show(meeting({ account_research: { icp_analysis: { beacon_angle: "Capacity" }, hunter_contacts: [{ first_name: "Ana", last_name: "Diaz" }] } }));
    expect(screen.getByText("Older research")).toBeInTheDocument();
    expect(screen.getByText("Capacity", { exact: false }).closest("details")).not.toHaveAttribute("open");
    expect(screen.queryByText(/Hunter/)).not.toBeInTheDocument();
    expect(screen.queryByText(/Ana Diaz/)).not.toBeInTheDocument();
  });

  it("asks for the account when none is linked", () => {
    show(meeting({ account: null }));
    expect(screen.getByText("No account linked")).toBeInTheDocument();
  });
});
