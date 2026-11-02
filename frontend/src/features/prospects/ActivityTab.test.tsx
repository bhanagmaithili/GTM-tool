import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { TooltipProvider } from "@/shared/ui";
import { ActivityTab } from "./ActivityTab";

const answer = vi.hoisted(() => ({ meetings: null as unknown }));

vi.mock("@/shared/api/generated/prospects/prospects", () => ({
  useGetProspectEngagement: () => ({ data: undefined, isLoading: false }),
  useGetProspectMeetings: () => ({ data: answer.meetings }),
}));
vi.mock("@/shared/api/generated/meetings/meetings", () => ({ useGetMeetingOptions: () => ({ data: undefined }) }));
vi.mock("./ProspectActivity", () => ({ ProspectActivity: () => <p>The timeline</p> }));

const meeting = {
  id: "m1", title: "Discovery with Acme", scheduled_at: "2026-10-20T16:00:00Z", duration_minutes: 30, status: "completed", type: null, outcome: null, account: { id: "a1", name: "Acme" }, deal: null, prepared: false,
  attendees: [{ name: "Pat Lee", email: "pat@acme.example", title: "VP Services", internal: false, prospect_id: "p1" }], speakers: [], summary: "They want go-lives under 90 days.", next_steps: ["Send the pricing"], notes: null, recording_id: "r1", recording_page: "https://tldv.example/r1",
};

function show() {
  render(
    <TooltipProvider>
      <MemoryRouter>
        <ActivityTab prospectId="p1" canComment now={new Date("2026-11-01T12:00:00Z")} />
      </MemoryRouter>
    </TooltipProvider>,
  );
}

describe("a person's Activity tab", () => {
  beforeEach(() => {
    answer.meetings = { upcoming: [], past: [] };
  });

  it("keeps what was said at each meeting: the summary, the next steps and the recording", () => {
    answer.meetings = { upcoming: [], past: [meeting] };
    show();

    expect(screen.getByText("They want go-lives under 90 days.")).toBeInTheDocument();
    expect(screen.getByText("Send the pricing")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Open in tl;dv/ })).toHaveAttribute("href", "https://tldv.example/r1");
    expect(screen.getByText("The timeline")).toBeInTheDocument();
  });

  it("says nothing about meetings when there are none", () => {
    show();

    expect(screen.queryByText("No meetings yet")).not.toBeInTheDocument();
    expect(screen.getByText("The timeline")).toBeInTheDocument();
  });
});
