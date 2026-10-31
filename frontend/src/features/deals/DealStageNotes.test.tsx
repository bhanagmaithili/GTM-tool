import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { DealDetail, DealOptions, LatestStageNote } from "@/shared/api/generated/model";
import { TooltipProvider } from "@/shared/ui";
import { DealStageNotes, StageNoteHint } from "./DealStageNotes";

const api = vi.hoisted(() => ({ notes: [] as unknown[], save: vi.fn(async () => ({})) }));

vi.mock("@tanstack/react-query", async (load) => ({ ...(await load<object>()), useQueryClient: () => ({ setQueryData: vi.fn() }) }));
vi.mock("@/shared/api/generated/deals/deals", () => ({
  useGetDealStageNotes: () => ({ data: api.notes, isLoading: false, error: null }),
  getGetDealQueryKey: () => ["deal"],
  getStageNoteAudio: vi.fn(),
  saveDealWatching: api.save,
}));

const options = { stages: [{ id: "demo_done", label: "Demo Done" }, { id: "closed_lost", label: "Closed Lost" }, { id: "closed_won", label: "Closed Won" }], close_reasons: [{ value: "lost_to_competitor", label: "Lost to competitor" }] } as unknown as DealOptions;
const deal = (fields: object = {}) => ({ id: "d1", keep_watching: "yes", watch_until: null, ...fields }) as unknown as DealDetail;
const note = (fields: object = {}) => ({ id: "n1", from_stage: "demo_done", to_stage: "closed_lost", author: { id: "u", name: "Ada" }, note: "They chose Kantata in the end.", has_audio: false, transcript_status: null, transcript_error: null, reason_category: "lost_to_competitor", competitor: "Kantata", keep_watching: "until", watch_until: "2027-03-01", reengage_trigger: "If they drop Kantata", created_at: "2026-10-30T10:00:00Z", ...fields });

function show(value: DealDetail = deal(), canEdit = true) {
  render(
    <TooltipProvider>
      <DealStageNotes deal={value} options={options} canEdit={canEdit} />
    </TooltipProvider>,
  );
}

describe("Stage notes on a deal", () => {
  beforeEach(() => {
    api.notes = [note()];
    api.save.mockClear();
  });

  it("shows the whole note", () => {
    show();
    expect(screen.getByText("Demo Done → Closed Lost")).toBeTruthy();
    expect(screen.getByText("Lost to competitor")).toBeTruthy();
    expect(screen.getByText("Kantata")).toBeTruthy();
    expect(screen.getByText("They chose Kantata in the end.")).toBeTruthy();
    expect(screen.getByText(/Worth re-engaging if: If they drop Kantata/)).toBeTruthy();
    expect(screen.getByText(/Watching until/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: /recording/ })).toBeNull();
  });

  it("names a win, and says what's happening with a recording", () => {
    api.notes = [note({ to_stage: "closed_won", reason_category: "deal_won", competitor: null, note: null, has_audio: true, transcript_status: "pending" }), note({ id: "n2", note: null, has_audio: true, transcript_status: "failed", transcript_error: "Transcription isn't set up here." })];
    show();
    expect(screen.getByText("Deal won")).toBeTruthy();
    expect(screen.getByText("The recording is being written out.")).toBeTruthy();
    expect(screen.getByText("Transcription isn't set up here.")).toBeTruthy();
    expect(screen.getAllByRole("button", { name: "Play the recording" })).toHaveLength(2);
  });

  it("says when there are none", () => {
    api.notes = [];
    show();
    expect(screen.getByText(/No notes yet/)).toBeTruthy();
  });

  it("turns watching back on without moving the deal", async () => {
    show(deal({ keep_watching: "no" }));
    expect(screen.queryByRole("button", { name: "Save" })).toBeNull();
    fireEvent.click(screen.getByRole("radio", { name: "Watching" }));
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(api.save).toHaveBeenCalledWith("d1", { keep_watching: "yes", watch_until: null }));
  });

  it("needs a date to watch until one", async () => {
    show();
    fireEvent.click(screen.getByRole("radio", { name: "Until a date" }));
    const save = screen.getByRole("button", { name: "Save" }) as HTMLButtonElement;
    expect(save.disabled).toBe(true);
    fireEvent.change(screen.getByLabelText("Stop watching after"), { target: { value: "2027-01-01" } });
    fireEvent.click(save);
    await waitFor(() => expect(api.save).toHaveBeenCalledWith("d1", { keep_watching: "until", watch_until: "2027-01-01" }));
  });

  it("is read-only for someone viewing as another person", () => {
    show(deal(), false);
    expect((screen.getByRole("radio", { name: "Not watching" }) as HTMLButtonElement).disabled).toBe(true);
  });
});

describe("The note on a deal card", () => {
  const latest = (fields: object): LatestStageNote => ({ to_stage: "cold", reason_category: "timing", note: "They went quiet.", author: "Ada", created_at: "2026-10-30T10:00:00Z", transcribing: false, ...fields });

  function hint(note: LatestStageNote) {
    render(
      <TooltipProvider>
        <StageNoteHint note={note} />
      </TooltipProvider>,
    );
  }

  it("carries the note", () => {
    hint(latest({}));
    expect(screen.getByLabelText("Stage note: They went quiet.")).toBeTruthy();
  });

  it("says when the words aren't there yet", () => {
    hint(latest({ note: null, transcribing: true }));
    expect(screen.getByLabelText("Stage note: A recording, being written out.")).toBeTruthy();
  });
});
