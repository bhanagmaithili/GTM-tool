import { act, fireEvent, render, renderHook, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { MeetingDetail, MeetingOptions } from "@/shared/api/generated/model";
import { ApiError } from "@/shared/api/http";
import { TooltipProvider } from "@/shared/ui";
import { MeetingOutcome } from "./MeetingOutcome";
import { useMeetingActions, type MeetingActions } from "./useMeetingActions";

const api = vi.hoisted(() => ({ cycle: null as unknown, update: vi.fn(() => Promise.resolve({})), noShow: vi.fn(() => Promise.resolve()), success: vi.fn(), error: vi.fn() }));

vi.mock("@tanstack/react-query", async (load) => ({ ...(await load<object>()), useQueryClient: () => ({ invalidateQueries: vi.fn() }) }));
vi.mock("@/shared/api/generated/deal-cycle/deal-cycle", () => ({ useGetDealCycle: () => ({ data: api.cycle }), getGetDealCycleQueryKey: () => ["cycle"], markMeetingNoShow: api.noShow, addMeetingNotes: vi.fn() }));
vi.mock("@/shared/api/legacyMeetings", () => ({ updateMeeting: api.update, recordingUrl: vi.fn() }));
vi.mock("@/features/plan/QualifyMeeting", () => ({ QualifyMeeting: () => null }));
vi.mock("./OutcomeNextMoves", () => ({ OutcomeNextMoves: () => null }));
vi.mock("@/shared/ui", async (load) => ({ ...(await load<object>()), toast: { success: api.success, error: api.error } }));

const outcome = { notes: null, summary: null, minutes: null, score: null, went_right: null, went_wrong: null, next_steps: null };
const meeting = (fields: Partial<MeetingDetail> = {}) => ({ id: "m1", title: "Acme demo", status: "scheduled", scheduled_at: "2026-10-30T10:00:00Z", deal: { id: "d1", name: "Acme", stage: "demo_done" }, twin_id: null, has_recording: false, recording: null, attendees: [], speakers: [], notetaker_notes: [], outcome, ...fields }) as unknown as MeetingDetail;
const options = { outcomes: [{ value: "completed", label: "Held", flags: { held: true } }, { value: "no_show", label: "No-show" }] } as unknown as MeetingOptions;
const actions = { save: vi.fn(), refresh: vi.fn(), setOutcome: vi.fn() } as unknown as MeetingActions;

function show(m: MeetingDetail, canEdit = true) {
  render(
    <MemoryRouter>
      <TooltipProvider>
        <MeetingOutcome meeting={m} options={options} actions={actions} canEdit={canEdit} now={new Date("2026-11-01T10:00:00Z")} team={[]} meId="u1" />
      </TooltipProvider>
    </MemoryRouter>,
  );
}

describe("the meeting's Outcome tab and the deal cycle", () => {
  beforeEach(() => {
    api.cycle = { assessment: null, prep: null, meetings: [] };
    vi.clearAllMocks();
  });

  it("offers to add notes only while the Deal Assistant is waiting on this meeting", () => {
    api.cycle = { assessment: null, prep: null, meetings: [{ meeting_id: "other", can_add_notes: true }] };
    show(meeting());
    expect(screen.queryByRole("button", { name: "Add notes" })).not.toBeInTheDocument();
  });

  it("finds the calendar meeting behind a recording's page, and opens the dialog for it", () => {
    api.cycle = { assessment: null, prep: null, meetings: [{ meeting_id: "calendar", title: "Acme demo", can_add_notes: true }] };
    show(meeting({ twin_id: "calendar" }));
    fireEvent.click(screen.getByRole("button", { name: "Add notes" }));
    expect(screen.getByRole("dialog")).toBeInTheDocument();
  });

  it("doesn't offer notes to someone viewing as a teammate", () => {
    api.cycle = { assessment: null, prep: null, meetings: [{ meeting_id: "m1", can_add_notes: true }] };
    show(meeting(), false);
    expect(screen.queryByRole("button", { name: "Add notes" })).not.toBeInTheDocument();
  });

  it("shows the Deal Assistant's assessment and points to the rest", () => {
    api.cycle = { assessment: { learned: "Budget is in Q1." }, prep: null, meetings: [], assessed_at: null };
    show(meeting());
    expect(screen.getByText("Budget is in Q1.")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Deal cycle tab/ })).toHaveAttribute("href", "/deals/d1?tab=cycle");
  });

  it("keeps real next steps in view and folds the old debrief away", () => {
    show(meeting({ outcome: { ...outcome, next_steps: "Send the scope.", score: 72, went_right: "Good rapport.", minutes: "Hi team" } }));
    expect(screen.getByText("Send the scope.").closest("details")).toBeNull();
    expect(screen.getByText("Good rapport.").closest("details")).not.toHaveAttribute("open");
    expect(screen.getByText("Older debrief")).toBeInTheDocument();
  });

  it("hides the sync's follow-up template when the meeting is on a deal", () => {
    show(meeting({ has_recording: true, recording: { follow_up_email_draft: "Hi Kim" } }));
    expect(screen.queryByText("Hi Kim")).not.toBeInTheDocument();
  });

  it("keeps that template when there's no deal to draft one", () => {
    api.cycle = undefined;
    show(meeting({ deal: null, has_recording: true, recording: { follow_up_email_draft: "Hi Kim" } }));
    expect(screen.getByText("Hi Kim")).toBeInTheDocument();
  });
});

describe("logging an outcome", () => {
  beforeEach(() => vi.clearAllMocks());
  const setOutcome = (status: string) => {
    const { result } = renderHook(() => useMeetingActions());
    return act(() => result.current.setOutcome("m1", status, status, "scheduled").then(() => undefined));
  };

  it("tells the deal cycle about a no-show, which drafts new times", async () => {
    await setOutcome("no_show");
    expect(api.update).toHaveBeenCalledWith("m1", { status: "no_show" });
    expect(api.noShow).toHaveBeenCalledWith("m1");
    expect(api.success).toHaveBeenCalledWith("New times are being drafted for you to approve");
  });

  it("says nothing when the deal cycle isn't following the meeting", async () => {
    api.noShow.mockRejectedValueOnce(new ApiError(404, "That meeting isn't on a deal."));
    await setOutcome("no_show");
    expect(api.error).not.toHaveBeenCalled();
  });

  it("says when telling the deal cycle really failed", async () => {
    api.noShow.mockRejectedValueOnce(new Error("Network down"));
    await setOutcome("no_show");
    expect(api.error).toHaveBeenCalledWith("Network down");
  });

  it("leaves other outcomes to the meeting alone", async () => {
    await setOutcome("completed");
    expect(api.noShow).not.toHaveBeenCalled();
  });

  it("doesn't tell the deal cycle when the outcome didn't save", async () => {
    api.update.mockRejectedValueOnce(new Error("No"));
    await setOutcome("no_show");
    expect(api.noShow).not.toHaveBeenCalled();
  });
});

describe("when a recording or notes don't show anyone from their side", () => {
  it("says so above the outcome buttons, for the rep to settle", () => {
    api.cycle = { assessment: null, prep: null, meetings: [] };
    show(meeting({ client_check: "Only our people spoke on the recording." } as Partial<MeetingDetail>));
    expect(screen.getByText(/Only our people spoke on the recording\. It isn't counted as held until you say so\./)).toBeInTheDocument();
  });

  it("stays quiet otherwise", () => {
    api.cycle = { assessment: null, prep: null, meetings: [] };
    show(meeting());
    expect(screen.queryByText(/isn't counted as held/)).not.toBeInTheDocument();
  });
});
