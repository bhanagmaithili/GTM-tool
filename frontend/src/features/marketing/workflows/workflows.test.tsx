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

const h = vi.hoisted(() => ({ role: "ceo", detail: null as unknown, save: vi.fn(), flow: vi.fn(), rows: [] as unknown[], error: null as unknown }));
vi.mock("@/shared/session/me", () => ({ useMe: () => ({ data: { role: h.role } }) }));
vi.mock("../goals/ChannelGoalsCard", () => ({ ChannelGoalsCard: ({ channelId }: { channelId: string }) => <p>Goals card for {channelId}</p> }));
vi.mock("@/shared/api/generated/marketing-workflows/marketing-workflows", () => ({
  useWorkflowChannels: () => ({ isPending: false, isError: !!h.error, error: h.error, data: h.error ? undefined : { channels: h.rows, categories: ["Content", "Organic and AEO", "Customer programs", "Partners and PR", "Demand gen", "ABM", "Events"], statuses: [{ value: "active", label: "Active" }, { value: "draft", label: "Draft (not started)" }] } }),
  useWorkflowChannelTypes: () => ({ isPending: false, isError: false, data: Array.from({ length: 13 }, (_, n) => ({ key: `t${n}`, label: `Type ${n}`, unit: "a piece", sections: ["Identity"], steps: ["Draft"], editable: n < 3, channels: n === 0 ? 40 : 1 })) }),
  useWorkflowChannel: () => ({ isPending: false, isError: !!h.error, error: h.error, data: h.error ? undefined : h.detail }),
  useWorkflowSaveSetup: () => ({ mutate: h.save, isPending: false }),
  useWorkflowNewFlow: () => ({ mutate: h.flow, isPending: false }),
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
    expect(within(list).getAllByText(/^Phase 1$|^Later phase$/).length).toBe(52);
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
  steps: [{ name: "Research", on: true }, { name: "Draft", on: true }], steps_are_default: true, steps_note: "This is the template for the channel. A new sequence copies it when it is created.", missing_required: ["Output goal and schedule: Starts on"],
  people: [{ id: "u1", name: "Harika" }], statuses: [{ value: "active", label: "Active" }, { value: "paused", label: "Paused" }, { value: "draft", label: "Draft (not started)" }, { value: "parked", label: "Parked" }], ...over }) as unknown as WorkflowChannelDetail;

describe("Workflows: a channel's setup", () => {
  it("has a Back button, shows the name instead of a box, greys the unavailable publish modes and keeps the new flow off", async () => {
    h.detail = detail();
    wrap(<ChannelSetupPage />, "/marketing/workflows/channels/id1");
    expect(screen.getByRole("link", { name: /Back to Channels/ }).getAttribute("href")).toBe("/marketing/workflows");
    expect(screen.queryByRole("textbox", { name: "Channel name" })).toBeNull();
    const option = screen.getByRole("option", { name: /Post automatically/ }) as HTMLOptionElement;
    expect(option.disabled).toBe(true);
    expect((screen.getByRole("switch", { name: "New flow for this channel" }) as HTMLElement).getAttribute("aria-checked")).toBe("false");
    expect(document.body.textContent).toContain("Still to fill in before it can be Active: Output goal and schedule: Starts on.");
    expect(document.body.textContent).toContain("A new sequence copies it");
    expect(within(screen.getByLabelText("Goals")).getByText("Goals card for id1")).toBeTruthy(); // the goals card replaces the old 'set on the Goals page' note
  });

  it("saves only what changed, in the section it changed in", async () => {
    h.detail = detail();
    h.save.mockClear();
    wrap(<ChannelSetupPage />, "/marketing/workflows/channels/id1");
    const save = screen.getByRole("button", { name: "Save setup" }) as HTMLButtonElement;
    expect(save.disabled).toBe(true);  // nothing changed yet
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
    await userEvent.click(screen.getByRole("switch", { name: "New flow for this channel" }));
    expect(h.flow).toHaveBeenCalledWith({ channelId: "id1", data: { on: true } }, expect.anything());
    expect(document.body.textContent).toContain("nothing is scheduled or sent");
  });

  it("makes the new flow switch read-only for anyone but the CEO, with the sign-off line, while setup stays editable", () => {
    h.detail = detail();
    h.role = "marketing_head";
    wrap(<ChannelSetupPage />, "/marketing/workflows/channels/id1");
    h.role = "ceo";
    expect((screen.getByRole("switch", { name: "New flow for this channel" }) as HTMLButtonElement).disabled).toBe(true);
    expect(document.body.textContent).toContain("Switching a channel on is done by the CEO after sign-off");
    expect(screen.getByRole("button", { name: "Save setup" })).toBeTruthy();
  });

  it("shows another kind of channel read-only with its Phase 2/3 note and no Save button", () => {
    h.detail = detail({ sections: [section("Identity", [], {}, false), section("Campaign", [], {}, false)] as never }, { name: "LinkedIn ads", editable: false, type_label: "Paid campaign" });
    wrap(<ChannelSetupPage />, "/marketing/workflows/channels/id2");
    expect(screen.queryByRole("button", { name: "Save setup" })).toBeNull();
    expect(document.body.textContent).toContain("Phase 2/3");
    expect((screen.getByRole("switch", { name: "New flow for this channel" }) as HTMLButtonElement).disabled).toBe(true);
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
