import { cleanup, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import type { DealCycleView, MeetingDetail } from "@/shared/api/generated/model";
import { TooltipProvider } from "@/shared/ui";
import { AgentBrief } from "./AgentBrief";

const onDeal = { deal: { id: "d1", name: "Acme - Beacon", stage: "demo_scheduled" }, prep: { agent_brief: true, researched: false, brief_due: true } } as unknown as MeetingDetail;
const view = (fields: Partial<DealCycleView> = {}) => ({ brief: null, highlights: null, attendees: [], answers: [], prep: null, brief_at: null, refreshing: false, ...fields }) as unknown as DealCycleView;

function show(meeting: MeetingDetail, cycle: DealCycleView | undefined, failed = false) {
  render(
    <MemoryRouter>
      <TooltipProvider>
        <AgentBrief meeting={meeting} view={cycle} loading={false} failed={failed} canEdit onLink={vi.fn()} />
      </TooltipProvider>
    </MemoryRouter>,
  );
}

describe("the Deal Assistant's brief on a meeting", () => {
  it("shows the highlights, who's joining and why, what they answered and the prep", () => {
    show(onDeal, view({
      highlights: "VP joining: lead with outcomes.", brief: "## Snapshot\nThe full text.", brief_at: "2026-11-01T10:00:00Z",
      attendees: [{ name: "Kim Ray", title: "VP Delivery", note: "Owns the budget", buying_role: "Economic buyer", linkedin_url: "javascript:alert(1)" }, { name: "Sam Lee", why: "Runs delivery" }],
      answers: [{ answer: "Workday", question: "Which system?" }, { reply: "Next quarter" }], prep: { objective: "Agree a pilot", who_to_bring: ["CTO", "Finance"] },
    })); // prettier-ignore
    expect(screen.getByText("VP joining: lead with outcomes.")).toBeInTheDocument();
    expect(screen.getByText("Kim Ray, VP Delivery").closest("a")).toBeNull(); // a link that isn't a web link stays plain text
    expect(screen.getByText(": Owns the budget")).toBeInTheDocument();
    expect(screen.getByText("Economic buyer")).toBeInTheDocument();
    expect(screen.getByText(": Runs delivery")).toBeInTheDocument();
    expect(screen.getByText("Which system? Workday")).toBeInTheDocument();
    expect(screen.getByText("Next quarter")).toBeInTheDocument();
    expect(screen.getByText("CTO; Finance")).toBeInTheDocument();
    expect(screen.queryByText(/Written before this meeting/)).not.toBeInTheDocument();
  });

  it("says when the brief it has was for an earlier meeting, and promises a newer one only if it's due", () => {
    show({ ...onDeal, prep: { agent_brief: false, researched: false, brief_due: true } } as MeetingDetail, view({ highlights: "From the first call." }));
    expect(screen.getByText(/A newer one comes/)).toBeInTheDocument();
    cleanup();
    show({ ...onDeal, prep: { agent_brief: false, researched: false, brief_due: false } } as MeetingDetail, view({ highlights: "From the first call." }));
    expect(screen.getByText("Written for an earlier meeting on this deal.")).toBeInTheDocument();
  });

  it("says a brief hasn't come back only when one is due", () => {
    show({ ...onDeal, prep: { agent_brief: false, researched: false, brief_due: true } } as MeetingDetail, view());
    expect(screen.getByText(/No brief has come back yet/)).toBeInTheDocument();
  });

  it("doesn't promise a brief on a meeting the Deal Assistant leaves alone", () => {
    show({ ...onDeal, prep: { agent_brief: false, researched: false, brief_due: false } } as MeetingDetail, view());
    expect(screen.getByText(/doesn't write a brief for this meeting/)).toBeInTheDocument();
    expect(screen.queryByText(/No brief has come back/)).not.toBeInTheDocument();
  });

  it("says a run is going only when one is", () => {
    show(onDeal, view({ refreshing: true }));
    expect(screen.getByText(/working on this deal now/)).toBeInTheDocument();
  });

  it("asks for a deal when the meeting has none", () => {
    show({ deal: null, prep: { agent_brief: false, researched: false, brief_due: false } } as unknown as MeetingDetail, undefined);
    expect(screen.getByText(/isn't on one yet/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Link the deal" })).toBeInTheDocument();
  });

  it("says when the brief couldn't be read", () => {
    show(onDeal, undefined, true);
    expect(screen.getByText("The brief didn't load")).toBeInTheDocument();
  });
});
