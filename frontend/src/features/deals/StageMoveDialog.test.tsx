import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { DealOptions } from "@/shared/api/generated/model";
import { TooltipProvider } from "@/shared/ui";
import { StageMoveDialog, type PendingMove } from "./StageMoveDialog";

const state = vi.hoisted(() => ({ mutate: vi.fn() }));

vi.mock("@/shared/api/generated/deals/deals", () => ({ useGetDeal: () => ({ data: undefined, isLoading: false }) }));
vi.mock("@/shared/session/me", () => ({ useMe: () => ({ data: { id: "me" } }) }));
vi.mock("./useMoveDeal", () => ({ useMoveDeal: () => ({ mutate: state.mutate, isPending: false }) }));

const options = {
  stages: [{ id: "demo_done", label: "Demo Done" }, { id: "cold", label: "Cold" }, { id: "closed_won", label: "Closed Won" }, { id: "poc_wip", label: "POC WIP" }],
  stage_rules: [{ value: "cold", label: "Cold", flags: { needs_note: true, requires_close_reason: true } }, { value: "closed_won", label: "Closed Won", flags: { needs_note: true } }, { value: "poc_wip", label: "POC WIP", flags: {} }],
  close_reasons: [{ value: "timing", label: "Timing" }, { value: "lost_to_competitor", label: "Lost to competitor" }],
  use_cases: [], meddpicc_dimensions: [], meddpicc_levels: [],
} as unknown as DealOptions; // prettier-ignore

const moveTo = (to: string): PendingMove => ({ deal: { id: "d1", name: "Acme - Beacon", stage: "demo_done", account: null, use_case: [] }, to });
const NOTE = "They went quiet after the pricing call last week.";

function show(to: string) {
  render(
    <TooltipProvider>
      <StageMoveDialog move={moveTo(to)} options={options} onClose={vi.fn()} />
    </TooltipProvider>,
  );
}

const moveButton = () => screen.getByRole("button", { name: "Yes, move it" }) as HTMLButtonElement;
const type = (label: RegExp, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });
const pickWatching = (name: string) => fireEvent.click(screen.getByRole("radio", { name }));

describe("Moving a deal into a stage that needs a note", () => {
  beforeEach(() => state.mutate.mockClear());

  it("can't be saved without a note, a reason and a keep-watching choice", () => {
    show("cold");
    expect(moveButton().disabled).toBe(true);
    type(/What happened/, "Too short");
    expect(screen.getByText(/9 so far/)).toBeTruthy();
    type(/What happened/, NOTE);
    expect(moveButton().disabled).toBe(true);
    type(/^Reason/, "timing");
    expect(moveButton().disabled).toBe(true);
    pickWatching("No");
    expect(moveButton().disabled).toBe(false);
    expect(screen.getByText(/stops until someone turns it back on/)).toBeTruthy();

    fireEvent.click(moveButton());
    expect(state.mutate.mock.calls[0][0]).toMatchObject({ dealId: "d1", to: "cold", reason: null, audio: null, stageNote: { note: NOTE, reason_category: "timing", keep_watching: "no", watch_until: null } });
  });

  it("asks which competitor, and for a date when watching until one", () => {
    show("cold");
    type(/What happened/, NOTE);
    type(/^Reason/, "lost_to_competitor");
    pickWatching("Until a date");
    expect(moveButton().disabled).toBe(true);
    type(/Which competitor/, "Kantata");
    expect(moveButton().disabled).toBe(true);
    fireEvent.change(screen.getByLabelText("Stop watching after"), { target: { value: "2099-01-01" } });
    expect(moveButton().disabled).toBe(false);
    fireEvent.click(moveButton());
    expect(state.mutate.mock.calls[0][0].stageNote).toMatchObject({ competitor: "Kantata", keep_watching: "until", watch_until: "2099-01-01" });
  });

  it("stops asking about watching once it's marked do not target", () => {
    show("cold");
    type(/What happened/, NOTE);
    type(/^Reason/, "timing");
    fireEvent.click(screen.getByLabelText("Do not target this account again"));
    expect(screen.queryByRole("radio", { name: "Yes" })).toBeNull();
    type(/Why not/, "Asked us to stop");
    expect(moveButton().disabled).toBe(false);
  });

  it("starts a win on Deal won", () => {
    show("closed_won");
    expect((screen.getByLabelText(/^Reason/) as HTMLSelectElement).value).toBe("deal_won");
  });

  it("offers a recording instead of typing", () => {
    show("cold");
    expect(screen.getByRole("button", { name: /Record instead/ })).toBeTruthy();
  });

  it("asks nothing of a stage without the rule", () => {
    show("poc_wip");
    expect(screen.queryByLabelText(/What happened/)).toBeNull();
    expect(moveButton().disabled).toBe(false);
  });
});
