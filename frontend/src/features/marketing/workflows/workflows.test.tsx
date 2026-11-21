import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import { navFor } from "@/app/shell/nav";
import type { WorkflowChannelDetail, WorkflowChannelRow } from "@/shared/api/generated/model";
import { ApiError } from "@/shared/api/http";
import { ChannelSetupPage } from "./ChannelSetupPage";
import { WorkflowChannelsPage } from "./WorkflowChannelsPage";

const h = vi.hoisted(() => ({ role: "ceo", detail: null as unknown, connections: [] as { key: string; status: string }[], templateEditable: true, approvers: [] as string[], save: vi.fn(), flow: vi.fn(), rows: [] as unknown[], error: null as unknown }));
vi.mock("@/shared/session/me", () => ({ useMe: () => ({ data: { role: h.role } }) }));
vi.mock("./sections/SectionPeople", () => ({ SectionPeople: () => <p>People section</p> }));
vi.mock("./sections/SectionSteps", () => ({ SectionSteps: () => <p>Steps section</p> }));
vi.mock("@/shared/api/generated/marketing-connections/marketing-connections", () => ({ useListMarketingConnections: () => ({ data: { items: h.connections } }) }));
vi.mock("./sections/ApproveSetupButton", () => ({ ApproveSetupButton: () => <button type="button">Approve setup</button> }));
vi.mock("./sections/useChannelTemplate", () => ({ useChannelTemplate: () => ({ save: vi.fn(), saving: false, query: { isPending: false }, view: { editable: h.templateEditable, template: { approver_ids: h.approvers } } }) }));
vi.mock("./sections/SectionApproval", () => ({ SectionApproval: () => <p>Approval section</p> }));
const openSection = async (name: string) => userEvent.click(within(screen.getByRole("navigation", { name: "Sections" })).getByRole("button", { name }));
vi.mock("../goals/ChannelGoalsCard", () => ({ ChannelGoalsCard: ({ channelId }: { channelId: string }) => <p>Goals card for {channelId}</p> }));
vi.mock("@/shared/api/generated/marketing-workflows/marketing-workflows", () => ({
  useWorkflowChannels: () => ({ isPending: false, isError: !!h.error, error: h.error, data: h.error ? undefined : { channels: h.rows, categories: ["Content", "Organic and AEO", "Customer programs", "Partners and PR", "Demand gen", "ABM", "Events"], statuses: [{ value: "active", label: "Active" }, { value: "draft", label: "Draft (not started)" }] } }),
  useWorkflowChannelTypes: () => ({ isPending: false, isError: false, data: Array.from({ length: 13 }, (_, n) => ({ key: `t${n}`, label: `Type ${n}`, unit: "a piece", sections: ["Identity"], steps: ["Draft"], editable: n < 3, channels: n === 0 ? 40 : 1 })) }),
  useWorkflowChannel: () => ({ isPending: false, isError: !!h.error, error: h.error, data: h.error ? undefined : h.detail }),
  useWorkflowSaveSetup: () => ({ mutate: h.save, isPending: false }),
  useWorkflowNewFlow: () => ({ mutate: h.flow, isPending: false }),
  useWorkflowLimits: () => ({ isPending: false, isError: true, data: undefined }), useWorkflowSaveLimit: () => ({ mutate: vi.fn(), isPending: false }), useWorkflowResetLimit: () => ({ mutate: vi.fn(), isPending: false }), getWorkflowLimitsQueryKey: () => ["limits"],
  getWorkflowChannelQueryKey: () => ["c"], getWorkflowChannelsQueryKey: () => ["cs"],
}));

const row = (n: number, over: Partial<WorkflowChannelRow> = {}) => ({ id: `id${n}`, name: `Channel ${n}`, category: n % 2 ? "Content" : "Events", type_key: "piece", type_label: "Piece", motion_key: "be-found", motion_name: "Be found", feeds: ["Be found"], status: n % 3 ? "active" : "draft",
  status_label: n % 3 ? "Active" : "Draft (not started)", status_reason: null, owner: null, approver: null, new_flow: false, editable: true, setup_started: false, missing: 0, target_label: null, fit: null, ...over }) as unknown as WorkflowChannelRow;
const wrap = (ui: React.ReactElement, path = "/") => render(<QueryClientProvider client={new QueryClient()}><MemoryRouter initialEntries={[path]}><Routes><Route path="*" element={ui} /></Routes></MemoryRouter></QueryClientProvider>);

describe("Workflows: Channels", () => {
  it("lists all 52 channels as links to their setup pages and filters them with the category tabs and one filter line", async () => {
    h.rows = Array.from({ length: 52 }, (_, n) => row(n, { owner: n % 4 === 0 ? { id: "u1", name: "Harika" } : null, new_flow: n % 5 === 0 }));
    wrap(<WorkflowChannelsPage />);
    const list = screen.getByRole("list", { name: "Channels" });
    expect(within(list).getAllByRole("link", { name: /^(Open setup|Set up)$/ })).toHaveLength(52); // one button per row, each a link to the channel
    expect(within(list).getByRole("link", { name: /Channel 7/ }).getAttribute("href")).toBe("/marketing/workflows/channels/id7");
    expect(within(list).getAllByText(/^Phase [123]$/).length).toBe(52);
    expect(within(list).getAllByText(/^(Configured today|Needs setup|Parked)$/).length).toBe(52);
    expect(screen.getAllByRole("tab").map((t) => t.textContent?.replace(/\d+$/, "").trim())).toEqual(["All", "Content", "Organic and AEO", "Customer programs", "Partners and PR", "Events", "ABM", "Demand gen"]); // the same seven, in the same order
    for (const li of within(list).getAllByRole("listitem")) expect(li.className).toContain("shrink-0"); // in a scrolling flex column a row that may shrink collapses to a stripe
    await userEvent.click(screen.getByRole("tab", { name: /^Events/ }));
    expect(within(screen.getByRole("list", { name: "Channels" })).getAllByRole("link", { name: /^(Open setup|Set up)$/ })).toHaveLength(26);
    await userEvent.selectOptions(screen.getByLabelText("Owner"), "u1");
    expect(within(screen.getByRole("list", { name: "Channels" })).getAllByRole("link", { name: /^(Open setup|Set up)$/ }).length).toBeLessThan(26);
    await userEvent.type(screen.getByLabelText("Search channels"), "Channel 8");
    expect(within(screen.getByRole("list", { name: "Channels" })).getAllByRole("link", { name: /^(Open setup|Set up)$/ })).toHaveLength(1);
  });

  it("reads the pill and the button from the template being complete, shows Phase 1/2/3 from the category and no old-flow status tag", () => {
    h.rows = [row(1, { name: "Done", category: "Content", template_ready: true, status: "draft", status_label: "Draft (not started)" }), row(2, { name: "Todo", category: "Events", template_ready: false, status: "active", status_label: "Active" }), row(3, { name: "Gone", category: "Customer programs", template_ready: true, status: "parked", status_label: "Parked" })];
    wrap(<WorkflowChannelsPage />);
    const [done, todo, gone] = within(screen.getByRole("list", { name: "Channels" })).getAllByRole("listitem");
    expect(within(done).getByText("Configured today")).toBeTruthy();
    expect(within(done).getByRole("link", { name: "Open setup" })).toBeTruthy();
    expect(within(done).getByText("Phase 1")).toBeTruthy();
    expect(within(todo).getByText("Needs setup")).toBeTruthy();
    expect(within(todo).getByRole("link", { name: "Set up" })).toBeTruthy();
    expect(within(todo).getByText("Phase 3")).toBeTruthy();
    expect(within(gone).getByText("Parked")).toBeTruthy();
    expect(within(gone).getByText("Phase 2")).toBeTruthy();
    for (const li of [done, todo, gone]) expect(li.textContent).not.toMatch(/Active|Draft|Paused/);
  });

  it("shows each channel by its display name (the registry name), never the plan's extra words", () => {
    h.rows = [row(1, { name: "Pre-event outreach (6 sequences)", display_name: "Pre-event outreach" } as never)];
    wrap(<WorkflowChannelsPage />);
    const li = within(screen.getByRole("list", { name: "Channels" })).getAllByRole("listitem")[0];
    expect(within(li).getByRole("link", { name: /Pre-event outreach/ }).textContent).not.toContain("sequences");
  });

  it("has one two-way switch to the Channel types view, with 13 types and the editable ones named in one line", async () => {
    h.rows = [row(1)];
    wrap(<WorkflowChannelsPage />);
    expect(screen.getAllByRole("radio")).toHaveLength(2);
    await userEvent.click(screen.getByRole("radio", { name: "Channel types" }));
    expect(within(screen.getByRole("list", { name: "Channel types" })).getAllByRole("listitem")).toHaveLength(13);
    expect(document.body.textContent).toContain("Editable now: Type 0, Type 1, Type 2.");
  });

  it("shows the chosen type with its badge, steps as a chain, setup tags and its channels grouped by category, and dims types with none in the chosen category", async () => {
    h.rows = [row(1, { type_key: "t0", name: "Blog articles", category: "Content" }), row(2, { type_key: "t5", name: "LinkedIn ads", category: "Demand gen", editable: false }), row(3, { type_key: "t0", name: "Newsletter (6 sequences)", display_name: "Newsletter", category: "Content" } as never)];
    wrap(<WorkflowChannelsPage />);
    await userEvent.click(screen.getByRole("radio", { name: "Channel types" }));
    const detail = screen.getByRole("region", { name: "Type 0" });
    expect(within(detail).getByRole("link", { name: "Newsletter" })).toBeTruthy(); // the chip shows the spec name (display_name), not the plan's raw wording
    expect(within(detail).queryByText(/sequences/)).toBeNull();
    expect(within(detail).getByText("Editable now")).toBeTruthy();
    expect(within(detail).getByLabelText("How a piece of work moves").textContent).toContain("Draft");
    expect(within(detail).getByText("2 of 3 channels use this type")).toBeTruthy();
    expect(within(detail).getByRole("link", { name: "Blog articles" }).getAttribute("href")).toBe("/marketing/workflows/channels/id1");
    await userEvent.click(screen.getByRole("button", { name: /Type 5/ }));
    const later = screen.getByRole("region", { name: "Type 5" });
    expect(within(later).getByText("Opens in a later phase, read-only")).toBeTruthy();
    expect(within(later).getByRole("link", { name: "LinkedIn ads" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: /edit/i })).toBeNull();
    await userEvent.click(screen.getByRole("tab", { name: /^Content/ }));
    expect(screen.getByRole("button", { name: /Type 5/ }).className).toContain("opacity-50"); // none of it in Content
    expect(screen.getByRole("region", { name: "Type 0" })).toBeTruthy(); // choosing Content selects the first type that has channels there
    await userEvent.click(screen.getByRole("tab", { name: /^Demand gen/ }));
    expect(screen.getByRole("region", { name: "Type 5" })).toBeTruthy(); // and Demand gen the one that has channels there
  });
});

const section = (name: string, fields: object[], values = {}, editable = true) => ({ name, fields, values, editable, note: editable ? null : "Phase 2/3: this type's module is not built yet, so its setup is shown here read-only." });
const detail = (over: Partial<WorkflowChannelDetail> = {}, ch: Partial<WorkflowChannelRow> = {}) => ({
  channel: row(1, { name: "Blog articles", ...ch }), type: { key: "piece", label: "Piece", unit: "a piece", sections: [], steps: [], editable: true, channels: 10 },
  sections: [section("Identity", []), section("Output goal and schedule", [{ key: "units", label: "Units per period", kind: "dropdown", options: [{ value: "2", label: "2" }, { value: "3", label: "3" }], default: "2", required: true, note: "", when_in: [] }]),
    section("Destination and publishing", [{ key: "publish_mode", label: "Publish mode", kind: "dropdown", options: [{ value: "draft", label: "Stage as a draft" }, { value: "auto", label: "Post automatically (needs the publishing API)", disabled: true }], required: true, note: "", when_in: [] }]),
    section("Result goals", []), section("Workflow steps", [])],
  identity: { category: "Content", category_default: "Content", category_options: ["Content", "Events", "ABM"], motions: ["Be found"], motions_default: ["Be found"], motion_options: ["Be found", "Be there", "ABM", "Advocacy"], overridden: false }, last_changed_by: { id: "u1", name: "Harika" }, last_changed_at: "2026-11-14T10:00:00Z",
  steps: [{ name: "Research", on: true }, { name: "Draft", on: true }], steps_are_default: true, steps_note: "This is the template for the channel's steps. Changes apply to new work; work already in progress keeps its own steps.", missing_required: ["Output goal and schedule: Starts on"],
  people: [{ id: "u1", name: "Harika" }], statuses: [{ value: "active", label: "Active" }, { value: "paused", label: "Paused" }, { value: "draft", label: "Draft (not started)" }, { value: "parked", label: "Parked" }], ...over }) as unknown as WorkflowChannelDetail;

describe("Workflows: a channel's setup", () => {
  it("has a Back button, shows the name instead of a box, greys the unavailable publish modes and keeps the new flow off", async () => {
    h.detail = detail();
    wrap(<ChannelSetupPage />, "/marketing/workflows/channels/id1");
    expect(screen.getByRole("link", { name: /Back to Channels/ }).getAttribute("href")).toBe("/marketing/workflows");
    expect(screen.queryByRole("textbox", { name: "Channel name" })).toBeNull();
    await openSection("Destination and publishing");
    const option = screen.getByRole("option", { name: /Post automatically/ }) as HTMLOptionElement;
    expect(option.disabled).toBe(true);
    await openSection("New flow");
    expect((screen.getByRole("switch", { name: "New flow for this channel" }) as HTMLElement).getAttribute("aria-checked")).toBe("false");
    expect(document.body.textContent).toContain("Still to fill in before it can be Active: Output goal and schedule: Starts on.");
    await openSection("Workflow steps");
    expect(document.body.textContent).toContain("template for the channel's steps");
    expect(screen.getByText("Steps section")).toBeTruthy();
    await openSection("Result goals");
    expect(within(screen.getByLabelText("Goals")).getByText("Goals card for id1")).toBeTruthy();
    await openSection("People and approval");
    expect(screen.getByText("People section")).toBeTruthy();
    expect(screen.getByText("Approval section")).toBeTruthy(); // the goals card replaces the old 'set on the Goals page' note
  });

  it("saves only what changed, in the section it changed in", async () => {
    h.detail = detail();
    h.save.mockClear();
    wrap(<ChannelSetupPage />, "/marketing/workflows/channels/id1");
    const save = screen.getByRole("button", { name: "Save setup" }) as HTMLButtonElement;
    expect(save.disabled).toBe(true);  // nothing changed yet
    await openSection("Output goal and schedule");
    await userEvent.selectOptions(screen.getByLabelText("Units per period"), "3");
    await userEvent.click(save);
    expect(h.save).toHaveBeenCalledTimes(1);
    expect(h.save.mock.calls[0][0]).toMatchObject({ channelId: "id1", data: { sections: { "Output goal and schedule": { units: "3" } } } });
    expect(Object.keys(h.save.mock.calls[0][0].data.sections)).toEqual(["Output goal and schedule"]);
  });

  it("switches the new flow on for a piece channel with one call and says what it does not do", async () => {
    h.detail = detail();
    h.flow.mockClear();
    wrap(<ChannelSetupPage />, "/marketing/workflows/channels/id1");
    await openSection("New flow");
    await userEvent.click(screen.getByRole("switch", { name: "New flow for this channel" }));
    expect(h.flow).toHaveBeenCalledWith({ channelId: "id1", data: { on: true } }, expect.anything());
    expect(document.body.textContent).toContain("nothing is scheduled or sent");
  });

  it("makes the new flow switch read-only for anyone but the CEO, with the sign-off line, while setup stays editable", async () => {
    h.detail = detail();
    h.role = "marketing_head";
    wrap(<ChannelSetupPage />, "/marketing/workflows/channels/id1");
    h.role = "ceo";
    await openSection("New flow");
    expect((screen.getByRole("switch", { name: "New flow for this channel" }) as HTMLButtonElement).disabled).toBe(true);
    expect(document.body.textContent).toContain("Switching a channel on is done by the CEO after sign-off");
    expect(screen.getByRole("button", { name: "Save setup" })).toBeTruthy();
  });

  it("shows another kind of channel read-only with its Phase 2/3 note and no Save button", async () => {
    h.detail = detail({ sections: [section("Identity", [], {}, false), section("Campaign", [], {}, false)] as never }, { name: "LinkedIn ads", editable: false, type_label: "Paid campaign" });
    wrap(<ChannelSetupPage />, "/marketing/workflows/channels/id2");
    expect(screen.queryByRole("button", { name: "Save setup" })).toBeNull();
    expect(document.body.textContent).toContain("Phase 2/3");
    await openSection("New flow");
    expect((screen.getByRole("switch", { name: "New flow for this channel" }) as HTMLButtonElement).disabled).toBe(true);
  });
});

describe("Workflows: the steps of a channel the template API does not take", () => {
  it("keeps the old steps editor, saved with the page's Save, when the type is not editable in the template API", async () => {
    h.detail = detail({}, { name: "Technical SEO", type_label: "Audit" });
    h.templateEditable = false;
    h.save.mockClear();
    wrap(<ChannelSetupPage />, "/marketing/workflows/channels/id3");
    await openSection("Workflow steps");
    expect(screen.queryByText("Steps section")).toBeNull();
    expect(screen.getByRole("list", { name: "Workflow steps" })).toBeTruthy();
    await userEvent.click(screen.getByRole("button", { name: /Move step 2 up/ }));
    await userEvent.click(screen.getByRole("button", { name: "Save setup" }));
    expect(h.save.mock.calls[0][0].data.steps).toHaveLength(2);
    h.templateEditable = true;
  });
  it("shows the template steps for a type the template API takes (Piece)", async () => {
    h.detail = detail();
    h.templateEditable = true;
    wrap(<ChannelSetupPage />, "/marketing/workflows/channels/id1");
    await openSection("Workflow steps");
    expect(screen.getByText("Steps section")).toBeTruthy();
    expect(screen.queryByRole("list", { name: "Workflow steps" })).toBeNull();
  });
});

describe("Workflows: Identity, People and the footer", () => {
  const withFields = () => detail({ sections: [
    section("Identity", [{ key: "what_for", label: "What it is for", kind: "text", note: "Up to 200 characters.", when_in: [] }], { what_for: "Answers buyers' questions" }),
    section("Output goal and schedule", []),
    section("People", [{ key: "researcher", label: "Researcher", kind: "person", when_in: [] }, { key: "approvers", label: "Approver", kind: "people", when_in: [] }, { key: "backup", label: "Backup", kind: "person", when_in: [] }]),
    section("Result goals", []), section("Workflow steps", [])] as never });
  it("puts the sections in the spec's order, with Identity (what it is for) editable and Category a select", async () => {
    h.detail = withFields();
    wrap(<ChannelSetupPage />, "/marketing/workflows/channels/id1");
    const names = within(screen.getByRole("navigation", { name: "Sections" })).getAllByRole("button").map((b) => b.textContent);
    expect(names).toEqual(["Summary", "Identity", "Output goal and schedule", "Result goals", "People and approval", "Workflow steps", "New flow", "Advanced"]);
    await openSection("Identity");
    expect((screen.getByLabelText("What it is for") as HTMLInputElement).value).toBe("Answers buyers' questions");
    expect(screen.getByLabelText("Category").tagName).toBe("SELECT");
    expect(screen.queryByLabelText("Owner or author")).toBeNull();
  });
  it("People shows CP1's author/approvers once, plus backup and escalation from the type, with no checkbox list", async () => {
    h.detail = withFields();
    wrap(<ChannelSetupPage />, "/marketing/workflows/channels/id1");
    await openSection("People and approval");
    expect(screen.getByText("People section")).toBeTruthy();
    expect(screen.getAllByLabelText("Owner or author")).toHaveLength(1); // one select, in People, not in Identity or Advanced
    expect(screen.getByLabelText("Backup")).toBeTruthy();
    expect(screen.queryByLabelText("Researcher")).toBeNull(); // CP1's section carries researcher and approvers
    expect(document.querySelector('input[type="checkbox"]')).toBeNull();
  });
  it("enables Category and Motions, sends them as an identity override (default = empty), and says who last changed the setup", async () => {
    h.detail = detail();
    h.save.mockClear();
    wrap(<ChannelSetupPage />, "/marketing/workflows/channels/id1");
    expect(screen.getByText(/Last changed by Harika, /)).toBeTruthy();
    await openSection("Identity");
    const category = screen.getByLabelText("Category") as HTMLSelectElement;
    expect(category.disabled).toBe(false);
    await userEvent.selectOptions(category, "Events");
    await userEvent.click(screen.getByRole("button", { name: /Motions it feeds: add or remove people/ }));
    await userEvent.click(screen.getByRole("menuitemcheckbox", { name: "Be there" }));
    await userEvent.click(screen.getByRole("button", { name: "Save setup" }));
    expect(h.save.mock.calls[0][0].data.identity).toEqual({ category: "Events", motions: ["Be found", "Be there"] });
  });
  it("has a sticky footer with Save and Cancel; Cancel puts back what was changed", async () => {
    h.detail = detail();
    wrap(<ChannelSetupPage />, "/marketing/workflows/channels/id1?open=Output%20goal%20and%20schedule"); // also checks the ?open= deep link
    expect(screen.getByText(/Changes apply to slots created after you save/)).toBeTruthy();
    const cancel = screen.getByRole("button", { name: "Cancel" }) as HTMLButtonElement;
    expect(cancel.disabled).toBe(true);
    await userEvent.selectOptions(screen.getByLabelText("Units per period"), "3");
    expect(cancel.disabled).toBe(false);
    await userEvent.click(cancel);
    expect((screen.getByLabelText("Units per period") as HTMLSelectElement).value).toBe("2");
    expect((screen.getByRole("button", { name: "Save setup" }) as HTMLButtonElement).disabled).toBe(true);
  });
});

describe("Workflows: Summary and time zone", () => {
  it("reads the Summary approvers from the template, not the older channel approver", () => {
    h.detail = detail({ people: [{ id: "u1", name: "Harika" }, { id: "u2", name: "Raghav" }] } as never, { approver: { id: "u1", name: "Harika" } } as never);
    h.approvers = ["u2"];
    wrap(<ChannelSetupPage />, "/marketing/workflows/channels/id1");
    h.approvers = [];
    const summary = screen.getByRole("region", { name: "Summary" });
    expect(within(summary).getByText("Raghav")).toBeTruthy();
    expect(summary.textContent).not.toMatch(/Approvers\s*Harika/);
  });
  it("splits what is still to fill in into Needed to approve (the server's template_gaps) and Recommended before the first piece publishes, each item opening its section, never saying Nothing while a list has items", async () => {
    h.detail = detail({ missing_required: [], recommended_gaps: ["Destination and publishing: Destination", "Output goal and schedule: Starts on"], next_slot_on: "2026-12-01", last_problem: "The checker answer was cut off." } as never, { template_ready: false, template_gaps: ["persona", "at least one step"] } as never);
    wrap(<ChannelSetupPage />, "/marketing/workflows/channels/id1");
    const summary = screen.getByRole("region", { name: "Summary" });
    const needed = within(summary).getByText("Needed to approve").parentElement as HTMLElement;
    expect(needed.textContent).toContain("persona");
    expect(needed.textContent).toContain("at least one step");
    const recommended = within(summary).getByText("Recommended before the first piece publishes").parentElement as HTMLElement;
    expect(recommended.textContent).toContain("Destination and publishing: Destination");
    expect(within(summary).getByText("The checker answer was cut off.")).toBeTruthy();
    expect(summary.textContent).not.toContain("Shown here once");
    await userEvent.click(within(needed).getByRole("button", { name: "at least one step" })); // the item opens its section
    expect(screen.getByRole("region", { name: "Workflow steps" })).toBeTruthy();
  });
  it("says Nothing: ready to approve when the server has no gaps, and still lists the recommended ones", () => {
    h.detail = detail({ missing_required: [], recommended_gaps: ["Content template: Voice"] } as never, { template_ready: true, template_gaps: [] } as never);
    wrap(<ChannelSetupPage />, "/marketing/workflows/channels/id1");
    const summary = screen.getByRole("region", { name: "Summary" });
    expect(summary.textContent).toContain("Nothing: ready to approve");
    expect(summary.textContent).toContain("Content template: Voice");
  });
  it("shows the last-changed time in the viewer's zone (a stored time with no offset is UTC) with the zone in a tooltip", () => {
    h.detail = detail({ last_changed_at: "2026-11-21T18:04:00" } as never);
    wrap(<ChannelSetupPage />, "/marketing/workflows/channels/id1");
    const when = screen.getByTitle(/Shown in your time zone/);
    const day = new Date("2026-11-21T18:04:00Z").toLocaleString(undefined, { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" });
    expect(when.textContent?.startsWith(day)).toBe(true);
    expect(when.textContent?.length).toBeGreaterThan(day.length + 1); // the zone name follows
  });
});

describe("the Workflows menu item", () => {
  it("is listed only with the marketing_admin capability, so nobody else has a menu item", () => {
    const labels = (can: (c: string) => boolean) => navFor(can, "marketing").flatMap((g) => g.items.map((i) => i.label));
    expect(labels(() => true)).toContain("Workflows");
    expect(labels((c) => c !== "marketing_admin")).not.toContain("Workflows");
    expect(labels(() => true).filter((l) => l === "Workflows")).toHaveLength(1);
    for (const workspace of ["sales", "partner"] as const) expect(navFor(() => true, workspace).flatMap((g) => g.items.map((i) => i.label))).not.toContain("Workflows");
  });
});

describe("Workflows: no access", () => {
  it("shows the no-access message with a Back link on the channels page and on a channel's page when the server answers 403, and a plain line otherwise", () => {
    h.error = new ApiError(403, "Forbidden");
    wrap(<WorkflowChannelsPage />);
    expect(screen.getByText("You do not have access to this page")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Back/ })).toBeInTheDocument();
    wrap(<ChannelSetupPage />, "/marketing/workflows/channels/id1");
    expect(screen.getAllByText("You do not have access to this page")).toHaveLength(2);
    h.error = new ApiError(500, "Oops");
    wrap(<WorkflowChannelsPage />);
    expect(screen.getByText("The channels could not load")).toBeInTheDocument();
    h.error = null;
  });
});
