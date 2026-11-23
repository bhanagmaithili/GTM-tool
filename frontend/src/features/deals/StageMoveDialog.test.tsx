import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { DealOptions } from "@/shared/api/generated/model";
import { TooltipProvider } from "@/shared/ui";
import { StageMoveDialog, type PendingMove } from "./StageMoveDialog";

const OPEN = { exempt: true, ready: true, items: [], request: null, can_ask: false, can_move_anyway: false, can_approve: false, stage: "", stage_label: "", read_at: null, read_note: null };
const state = vi.hoisted(() => ({ mutate: vi.fn(), ask: vi.fn(), readiness: null as unknown, deal: { id: "d1", meddpicc: { dimensions: [{ key: "champion", level: 1, notes: "Dana is keen" }] } } }));

// One deal object for every render, as the query cache gives: a new one each time would loop the dialog's effects.
vi.mock("@/shared/api/generated/deals/deals", () => ({ useGetDeal: () => ({ data: state.deal, isLoading: false }) }));
vi.mock("@/shared/api/generated/meddpicc/meddpicc", () => ({
  useAskToMove: () => ({ mutate: state.ask, isPending: false }),
  useDeclineMove: () => ({ mutate: vi.fn(), isPending: false }),
  useWithdrawMove: () => ({ mutate: vi.fn(), isPending: false }),
}));
vi.mock("@/shared/session/me", () => ({ useMe: () => ({ data: { id: "me" } }) }));
vi.mock("./useMoveDeal", () => ({ useMoveDeal: () => ({ mutate: state.mutate, isPending: false }) }));
vi.mock("./useRefreshDeals", () => ({ useRefreshDeals: () => vi.fn() }));
vi.mock("./readiness", async (actual) => ({
  ...(await actual<typeof import("./readiness")>()),
  useReadiness: () => ({ data: state.readiness ?? OPEN, isLoading: false, isError: false, reading: false, readAgain: vi.fn() }),
}));

const options = {
  stages: [{ id: "demo_done", label: "Demo Done" }, { id: "cold", label: "Cold" }, { id: "closed_won", label: "Closed Won" }, { id: "poc_wip", label: "POC WIP" }, { id: "reprospect", label: "Reprospect" }],
  stage_rules: [{ value: "cold", label: "Cold", flags: { needs_note: true, requires_close_reason: true } }, { value: "closed_won", label: "Closed Won", flags: { needs_note: true } }, { value: "poc_wip", label: "POC WIP", flags: {} }, { value: "reprospect", label: "Reprospect", flags: { needs_note: true } }],
  close_reasons: [{ value: "timing", label: "Timing" }, { value: "lost_to_competitor", label: "Lost to competitor" }, { value: "no_show", label: "No Show" }, { value: "other", label: "Other" }],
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
  beforeEach(() => {
    state.mutate.mockClear();
    state.readiness = null;
  });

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

describe("Moving a deal that's short of the MEDDPICC its stage asks", () => {
  const short = { key: "champion", label: "Champion", needed: 2, level: 1, supports: 1, why: "Dana is friendly, but hasn't acted for us yet.", state: "level", problem: "Champion: Validated needed, you have Identified" };
  beforeEach(() => {
    state.mutate.mockClear();
    state.ask.mockClear();
    state.readiness = { ...OPEN, exempt: false, ready: false, items: [short], stage: "poc_wip", stage_label: "POC WIP", can_ask: true };
  });

  it("says what's short, won't move, and lets the AE ask the Head of Sales with a reason", () => {
    show("poc_wip");
    expect(screen.getByText("Validated needed, you have Identified")).toBeTruthy();
    expect(screen.getByText(/Beacon AI: Dana is friendly/)).toBeTruthy();
    expect(moveButton().disabled).toBe(true);
    fireEvent.click(screen.getByRole("button", { name: "Ask the Head of Sales…" }));
    const send = screen.getByRole("button", { name: "Send to the Head of Sales" }) as HTMLButtonElement;
    expect(send.disabled).toBe(true);
    type(/Why it should move/, "Their board meets Friday; Dana is introducing us.");
    fireEvent.click(send);
    expect(state.ask.mock.calls[0][0]).toEqual({ dealId: "d1", data: { to_stage: "poc_wip", reason: "Their board meets Friday; Dana is introducing us." } });
    expect(state.mutate).not.toHaveBeenCalled();
  });

  it("lets the Head of Sales move it anyway, with the reason on the move", () => {
    state.readiness = { ...(state.readiness as object), can_ask: false, can_move_anyway: true };
    show("poc_wip");
    fireEvent.click(screen.getByRole("button", { name: "Move anyway…" }));
    type(/Why it should move anyway/, "Signed off with their CFO on the call today.");
    fireEvent.click(screen.getByRole("button", { name: "Move anyway" }));
    expect(state.mutate.mock.calls[0][0]).toMatchObject({ dealId: "d1", to: "poc_wip", override: { moveAnywayReason: "Signed off with their CFO on the call today." } });
  });

  it("moves once it has what the stage asks", () => {
    state.readiness = { ...(state.readiness as object), ready: true, can_ask: false, items: [{ ...short, level: 2, supports: 2, state: "ok", problem: null }] };
    show("poc_wip");
    expect(screen.getByText("Validated · the notes back it")).toBeTruthy();
    expect(moveButton().disabled).toBe(false);
  });
});

describe("A background refetch while the rep is typing", () => {
  beforeEach(() => {
    state.mutate.mockClear();
    state.readiness = null;
  });

  // The board and the deal page rebuild the pending move on every refetch: a NEW object for the same deal and stage.
  const again = (view: ReturnType<typeof render>, to: string) =>
    view.rerender(
      <TooltipProvider>
        <StageMoveDialog move={moveTo(to)} options={options} onClose={vi.fn()} />
      </TooltipProvider>,
    );
  const open = (to: string) =>
    render(
      <TooltipProvider>
        <StageMoveDialog move={moveTo(to)} options={options} onClose={vi.fn()} />
      </TooltipProvider>,
    );

  it("keeps the typed note, reason and watching choice, and still moves", () => {
    const view = open("cold");
    type(/What happened/, NOTE);
    type(/^Reason/, "timing");
    pickWatching("No");
    again(view, "cold");
    again(view, "cold");
    expect((screen.getByLabelText(/What happened/) as HTMLTextAreaElement).value).toBe(NOTE);
    expect((screen.getByLabelText(/^Reason/) as HTMLSelectElement).value).toBe("timing");
    expect(moveButton().disabled).toBe(false);
    fireEvent.click(moveButton());
    expect(state.mutate.mock.calls[0][0]).toMatchObject({ dealId: "d1", to: "cold", stageNote: { note: NOTE, reason_category: "timing", keep_watching: "no" } });
  });

  it("starts the form again for a different stage", () => {
    const view = open("cold");
    type(/What happened/, NOTE);
    again(view, "reprospect");
    expect((screen.getByLabelText(/What happened/) as HTMLTextAreaElement).value).toBe("");
  });

  it("says why Yes, move it is off while the note is short, then goes quiet", () => {
    open("reprospect");
    type(/What happened/, "Too short");
    expect(moveButton().disabled).toBe(true);
    expect(screen.getByTestId("move-blocker").textContent).toMatch(/at least 30 characters/);
    type(/What happened/, NOTE);
    expect(screen.getByTestId("move-blocker").textContent).toMatch(/Pick a reason/);
  });

  it.each([
    ["no_show", "No Show"],
    ["other", "Other"],
  ])("moves a deal back from Demo Done to Reprospect with %s", (reason) => {
    const view = open("reprospect");
    type(/What happened/, "Nobody joined the call; we waited fifteen minutes.");
    type(/^Reason/, reason);
    pickWatching("Yes");
    again(view, "reprospect");
    expect(moveButton().disabled).toBe(false);
    fireEvent.click(moveButton());
    expect(state.mutate.mock.calls[0][0]).toMatchObject({ dealId: "d1", to: "reprospect", stageNote: { note: "Nobody joined the call; we waited fifteen minutes.", reason_category: reason, keep_watching: "yes" } });
  });
});
