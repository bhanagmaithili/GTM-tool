import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { TooltipProvider } from "@/shared/ui";
import { ApiError } from "@/shared/api/http";
import { PlanPage } from "./PlanPage";

const api = vi.hoisted(() => ({ list: vi.fn(), save: vi.fn(), move: vi.fn(), add: vi.fn(), create: vi.fn(), run: vi.fn(), write: vi.fn(), done: vi.fn(), admin: true, me: "u1", error: null as unknown }));
vi.mock("@/shared/session/me", () => ({ useCan: () => api.admin, useMe: () => ({ data: { id: api.me } }) }));
vi.mock("./planApi", async (original) => ({
  ...(await original<typeof import("./planApi")>()),
  useSlots: (channel: string) => ({ data: api.error ? undefined : api.list(channel), isLoading: false, error: api.error }),
  useSlotOptions: () => ({ data: { readers: ["CFO", "Delivery director"], angles: ["How-to", "Opinion"], ctas: ["Book a demo", "None"], proof_points: ["Case study", "Approved customer numbers"], max_move_days: 5 } }),
  useSaveBrief: () => ({ mutateAsync: api.save, isPending: false }),
  useMoveDate: () => ({ mutateAsync: api.move, isPending: false }),
  useAddSlot: () => ({ mutateAsync: api.add, isPending: false }),
  useCreateSlots: () => ({ mutateAsync: api.create, isPending: false }),
  useRunNow: () => ({ mutateAsync: api.run, isPending: false }),
  useWriteMyself: () => ({ mutateAsync: api.write, isPending: false }),
  useStepDone: () => ({ mutate: api.done, isPending: false }),
}));

const brief = (over = {}) => ({ topic: null, keyword_source: null, hand_keywords: [], reader: null, angle: null, cta: "Book a demo", proof_points: [], notes: null, ...over });
const slot = (over = {}) => ({ run_id: "r1", channel: "Blog articles", sequence_name: "Blog", publish_on: "2026-12-09", planned_on: "2026-12-09", starts_on: "2026-12-02", slot_state: "to_plan", brief: brief(), missing: ["A topic", "A keyword set"], research_state: "none", research_keywords: [], owner: null, ...over });

function show(entry = "/") {
  return render(
    <QueryClientProvider client={new QueryClient()}>
      <TooltipProvider>
        <MemoryRouter initialEntries={[entry]}>
          <PlanPage />
        </MemoryRouter>
      </TooltipProvider>
    </QueryClientProvider>,
  );
}

describe("PlanPage", () => {
  beforeEach(() => {
    cleanup();
    api.list.mockReset().mockReturnValue({ to_plan: [slot()], in_queue: [slot({ run_id: "r2", slot_state: "in_queue", missing: [], brief: brief({ topic: "Invoices" }) })], channels: ["Blog articles"], notes: [] });
    api.save.mockReset().mockResolvedValue({});
    api.move.mockReset().mockResolvedValue({});
    api.add.mockReset().mockResolvedValue({});
    api.create.mockReset().mockResolvedValue({ created: 0, channels: [] });
    api.run.mockReset().mockResolvedValue({ slot: {}, message: "Started: the draft is on its way." });
    api.write.mockReset().mockResolvedValue({});
    api.admin = true;
  });

  it("has To plan and In queue as two sections, a Back button, a dropdown filter, no tabs and no review, approve or publish button", () => {
    show();
    expect(screen.getByRole("region", { name: "To plan" })).toBeTruthy();
    expect(screen.getByRole("region", { name: "In queue" })).toBeTruthy();
    expect(screen.getByRole("button", { name: /back/i })).toBeTruthy();
    expect(screen.getAllByRole("combobox").length).toBe(3); // Channel, Week, Owner on one line
    expect(screen.queryByRole("tab")).toBeNull();
    expect(screen.queryByRole("button", { name: /approve|publish|send/i })).toBeNull();
    expect(screen.getByText("2 to fill in")).toBeTruthy();
  });

  it("opens the brief in a drawer, shows the research read only, points to Research until it is approved, and saves the brief", async () => {
    show();
    await userEvent.click(screen.getByText("No topic yet"));
    expect(screen.getByLabelText("Research summary")).toBeTruthy();
    expect(screen.queryByRole("textbox", { name: "Topic" })).toBeNull();
    expect(screen.queryByRole("option", { name: /approved set for this slot/i })).toBeNull();
    expect(screen.getByRole("link", { name: /finish it in research/i })).toBeTruthy();
    await userEvent.click(screen.getByRole("button", { name: "Save brief" }));
    expect(api.save).toHaveBeenCalledWith({ runId: "r1", body: expect.objectContaining({ cta: "Book a demo" }) });
  });

  it("moves the publish date from the drawer", async () => {
    api.list.mockReturnValue({ to_plan: [slot({ research_state: "approved", research_keywords: [{ keyword: "psa billing", impressions: 300, clicks: 9, source: "search_console" }] })], in_queue: [], channels: [], notes: [] });
    show();
    await userEvent.click(screen.getByText("No topic yet"));
    expect(screen.getByText("psa billing")).toBeTruthy();
    expect(screen.queryByRole("link", { name: /finish it in research/i })).toBeNull();
    const input = screen.getByLabelText("Move the publish date") as HTMLInputElement;
    await userEvent.clear(input);
    await userEvent.type(input, "2026-12-11");
    await userEvent.click(screen.getByRole("button", { name: "Move date" }));
    expect(api.move).toHaveBeenCalledWith({ runId: "r1", publishOn: "2026-12-11" });
  });

  it("shows the backend's note that a channel must be set up and approved", () => {
    api.list.mockReturnValue({ to_plan: [], in_queue: [], channels: [], notes: ["Employee share kit: set up and approve this channel to start slots."] });
    show();
    expect(screen.getByRole("status").textContent).toBe("Employee share kit: set up and approve this channel to start slots.");
  });

  it("opens the slot's own drawer when the address names it with ?slot=", () => {
    show("/?slot=r1");
    expect(screen.getByRole("dialog")).toBeTruthy();
  });

  it("opens no drawer without ?slot= or when the slot is not in the list", () => {
    show();
    expect(screen.queryByRole("dialog")).toBeNull();
    cleanup();
    show("/?slot=nope");
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("says there is no access when the server answers 403, and a plain line for any other failure", () => {
    api.error = new ApiError(403, "Forbidden");
    show();
    expect(screen.getByText("You do not have access to this page")).toBeInTheDocument();
    cleanup();
    api.error = new ApiError(500, "Oops");
    show();
    expect(screen.getByText("Plan didn't load")).toBeInTheDocument();
    api.error = null;
  });

  it("filters by week and owner and adds an unplanned piece with an optional topic", async () => {
    api.list.mockReturnValue({
      to_plan: [slot({ owner: { id: "u1", name: "Harika" } }), slot({ run_id: "r3", publish_on: "2026-12-16", owner: { id: "u2", name: "Vinay" }, brief: brief({ topic: "Second" }) })],
      in_queue: [], channels: ["Blog articles"], addable: ["Blog articles", "Employee share kit", "Newsletter"], notes: ["Slots come from the goals."],
    });
    show();
    expect(screen.getByText("Slots come from the goals.")).toBeTruthy();
    expect(screen.getByText("No topic yet")).toBeTruthy();
    expect(screen.getByText("Second")).toBeTruthy();
    await userEvent.selectOptions(screen.getByRole("combobox", { name: "Owner" }), "u2");
    expect(screen.queryByText("No topic yet")).toBeNull();
    expect(screen.getByText("Second")).toBeTruthy();
    await userEvent.selectOptions(screen.getByRole("combobox", { name: "Owner" }), "");
    await userEvent.selectOptions(screen.getByRole("combobox", { name: "Week" }), "2026-12-07"); // the week of 9 Dec starts Monday 7 Dec
    expect(screen.getByText("No topic yet")).toBeTruthy();
    expect(screen.queryByText("Second")).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: /add an unplanned piece/i }));
    const dialog = within(screen.getByRole("dialog"));
    await userEvent.selectOptions(dialog.getByRole("combobox", { name: "Channel" }), "Employee share kit");
    await userEvent.type(dialog.getByLabelText("Publish date"), "2026-12-10");
    await userEvent.type(dialog.getByLabelText("Topic (optional)"), "Kit refresh");
    await userEvent.click(dialog.getByRole("button", { name: "Add to To plan" }));
    expect(api.add).toHaveBeenCalledWith({ channel: "Employee share kit", publish_on: "2026-12-10", topic: "Kit refresh" });
  });

  it("Create slots now is for admins only and says how many slots were made, or why a channel made none", async () => {
    api.create.mockResolvedValue({ created: 2, channels: [{ channel: "Blog articles", created: 2, note: null }, { channel: "Employee share kit", created: 0, note: "set up and approve this channel to start slots." }] });
    show();
    await userEvent.click(screen.getByRole("button", { name: "Create slots now" }));
    expect(api.create).toHaveBeenCalled();
    expect(await screen.findByText("2 slots made")).toBeTruthy();
    expect(screen.getByText("Employee share kit: set up and approve this channel to start slots.")).toBeTruthy();
    cleanup();
    api.admin = false;
    show();
    expect(screen.queryByRole("button", { name: "Create slots now" })).toBeNull();
  });

  it("Run now is an admin button on each slot waiting to start; it starts that slot without opening the brief and says what happened", async () => {
    show();
    const buttons = screen.getAllByRole("button", { name: /^Run now:/ });
    expect(buttons.length).toBe(2);
    await userEvent.click(buttons[0]);
    expect(api.run).toHaveBeenCalledWith("r1");
    expect(await screen.findByText("Started: the draft is on its way.")).toBeTruthy();
    expect(screen.queryByRole("dialog")).toBeNull();
    api.run.mockRejectedValueOnce(new Error("Pick the agent for this step first."));
    await userEvent.click(screen.getAllByRole("button", { name: /^Run now:/ })[1]);
    expect(await screen.findByText("Pick the agent for this step first.")).toBeTruthy();
    cleanup();
    api.admin = false;
    show();
    expect(screen.getAllByRole("button", { name: /^Run now:/ }).length).toBeGreaterThan(0); // the server decides: the step's person may, anyone else is refused in words
  });

  it("Run now is also on a started slot with no piece (Running, Needs attention) and never on one that is Done or has its piece", async () => {
    api.list.mockReturnValue({
      to_plan: [], in_queue: [], channels: ["Blog articles"], notes: [],
      started: [slot({ run_id: "s1", slot_state: "triggered", lane: "running", piece_id: null, missing: [] }), slot({ run_id: "s2", publish_on: "2026-12-03", slot_state: "triggered", lane: "needs_attention", note: "Needs attention: no agent is named.", piece_id: null, missing: [] }),
        slot({ run_id: "s3", publish_on: "2026-12-02", slot_state: "triggered", lane: "done", piece_id: "p1", missing: [] })],
    });
    show();
    expect(screen.getAllByRole("button", { name: /^Run now:/ }).length).toBe(2);
    await userEvent.click(screen.getAllByRole("button", { name: /^Run now:/ })[1]);
    expect(api.run).toHaveBeenCalledWith("s2");
  });
  it("shows a project's step in the Started row and offers Mark done / Approve / Launch (with a date) only to the step's person or an admin; no Run now on a project", async () => {
    const project = (over = {}) => ({ ...slot({ run_id: "p1", slot_state: "triggered", missing: [] }), project: true, lane: "running", step_text: "Step 2 of 5: Build (Vinay)", step_person_id: "u1", step_kind: "review", ...over });
    api.admin = false;
    api.list.mockReturnValue({ to_plan: [], in_queue: [], started: [project(), project({ run_id: "p2", step_text: "Step 5 of 5: Launch (Harika)", step_kind: "publish" }), project({ run_id: "p3", step_person_id: "someone-else", step_text: "Step 3 of 5: Test (Anna)" })], channels: ["Blog articles"], notes: [] });
    show();
    expect(screen.getByText("Step 2 of 5: Build (Vinay)")).toBeTruthy();
    expect(screen.getAllByRole("button", { name: "Mark done" })).toHaveLength(1);  // only the viewer's own step: p3 is someone else's
    await userEvent.click(screen.getByRole("button", { name: "Mark done" }));
    expect(api.done).toHaveBeenCalledWith({ runId: "p1", launchOn: undefined });
    const launch = screen.getByRole("button", { name: "Launch" });
    expect((launch as HTMLButtonElement).disabled).toBe(true);  // a launch date first
    await userEvent.type(screen.getByLabelText("Launch date"), "2026-12-18");
    await userEvent.click(launch);
    expect(api.done).toHaveBeenLastCalledWith({ runId: "p2", launchOn: "2026-12-18" });
    expect(screen.queryByRole("button", { name: /^Run now:/ })).toBeNull();
    api.admin = true;
  });

  it("Write it myself starts a slot by hand for a planner who is not an admin, asks no agent, and says where the draft is", async () => {
    api.admin = false;
    show();
    await userEvent.click(screen.getAllByRole("button", { name: /^Write it myself:/ })[0]);
    await userEvent.click(screen.getByRole("button", { name: /^Confirm write it myself:/ }));
    expect(api.write).toHaveBeenCalledWith("r1");
    expect(api.run).not.toHaveBeenCalled();
    expect(await screen.findByText(/empty draft is in Pieces/)).toBeTruthy();
  });

  it("Write it myself asks first, and Cancel starts nothing", async () => {
    api.write.mockClear();
    show();
    await userEvent.click(screen.getAllByRole("button", { name: /^Write it myself:/ })[0]);
    expect(screen.getByText(/No agent draft, no checker run/)).toBeTruthy();
    await userEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(api.write).not.toHaveBeenCalled();
  });
  it("Write it myself never fails silently: a refusal shows its words as an alert-style status", async () => {
    api.admin = false;
    api.write.mockRejectedValueOnce(new Error("Plan is for the marketing admin and the person whose step it is on this channel."));
    show();
    await userEvent.click(screen.getAllByRole("button", { name: /^Write it myself:/ })[0]);
    await userEvent.click(screen.getByRole("button", { name: /^Confirm write it myself:/ }));
    expect(await screen.findByText(/Plan is for the marketing admin and the person whose step/)).toBeTruthy();
    api.admin = true;
  });

  it("the brief takes proof points as claim text, one per line, and saves them with the brief", async () => {
    show();
    await userEvent.click(screen.getByText("No topic yet"));
    const field = await screen.findByLabelText(/Proof points as claims/);
    await userEvent.type(field, "Cut go-live to six weeks{enter}Used by 12 customers");
    await userEvent.click(screen.getByRole("button", { name: "Save brief" }));
    expect(api.save.mock.calls[0][0].body.proof_text).toEqual(["Cut go-live to six weeks", "Used by 12 customers"]);
  });

  it("a started slot reads Drafting, Packaging or Not packaged with the reason, never Done, while its piece exists but the agent is still working or packaging failed", async () => {
    api.list.mockReturnValue({ to_plan: [], in_queue: [], channels: ["Blog articles"], notes: [], started: [
      slot({ run_id: "d1", slot_state: "triggered", lane: "drafting", note: "Drafting: the agent is writing the draft in Studio.", piece_id: "p1", piece_title: "Encore", missing: [] }),
      slot({ run_id: "k1", publish_on: "2026-12-03", slot_state: "triggered", lane: "packaging", note: "Packaging: the agent is packaging the approved piece.", piece_id: "p2", piece_title: "Kit", missing: [] }),
      slot({ run_id: "n1", publish_on: "2026-12-04", slot_state: "triggered", lane: "needs_attention", note: "Not packaged: Pick the agent for this step first.", piece_id: "p3", piece_title: "Note", missing: [] })] });
    show();
    expect(await screen.findByText("Drafting")).toBeTruthy();
    expect(screen.getByText("Packaging")).toBeTruthy();
    expect(screen.getByText(/Not packaged: Pick the agent for this step first\./)).toBeTruthy();
    expect(screen.queryByText("Done")).toBeNull();
  });

  it("a comparison page slot's brief asks for the competitor and research notes and saves them; another channel does not", async () => {
    api.list.mockReturnValue({ to_plan: [slot({ needs_competitor: true })], in_queue: [], channels: ["Comparison pages"], notes: [] });
    show();
    await userEvent.click(screen.getByText("No topic yet"));
    await userEvent.type(screen.getByLabelText("Competitor"), "Acme");
    await userEvent.type(screen.getByLabelText("Research notes about the competitor"), "Acme pricing: per seat");
    await userEvent.click(screen.getByRole("button", { name: "Save brief" }));
    expect(api.save.mock.calls[0][0].body).toMatchObject({ competitor: "Acme", competitor_notes: "Acme pricing: per seat" });
    cleanup();
    api.list.mockReturnValue({ to_plan: [slot()], in_queue: [], channels: ["Blog articles"], notes: [] });
    show();
    await userEvent.click(screen.getByText("No topic yet"));
    expect(screen.queryByLabelText("Competitor")).toBeNull();
  });
});
