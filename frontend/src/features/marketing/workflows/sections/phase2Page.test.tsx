import { cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ChannelSetupPage } from "../ChannelSetupPage";

const h = vi.hoisted(() => ({ setupSave: vi.fn(), templateSave: vi.fn(), resets: [] as number[] }));
vi.mock("@/shared/session/me", () => ({ useMe: () => ({ data: { role: "ceo" } }) }));
vi.mock("../../goals/ChannelGoalsCard", () => ({ ChannelGoalsCard: () => <p>goals</p> }));
vi.mock("@/shared/api/generated/marketing-connections/marketing-connections", () => ({ useListMarketingConnections: () => ({ data: { items: [] } }) }));
vi.mock("../sections/ApproveSetupButton", () => ({ ApproveSetupButton: () => <button type="button">Approve setup</button> }));
vi.mock("../sections/SectionSteps", () => ({ SectionSteps: ({ onPatch, resetKey }: { onPatch: (p: unknown) => void; resetKey: number }) => { h.resets.push(resetKey); return <button type="button" onClick={() => onPatch({ template: { steps: [{ kind: "agent" }] } })}>edit steps</button>; } }));
vi.mock("../sections/SectionPeople", () => ({ SectionPeople: ({ onPatch }: { onPatch: (p: unknown) => void }) => <button type="button" onClick={() => onPatch({ template: { persona: "VP" }, researcher: "u1" })}>edit people</button> }));
vi.mock("../sections/SectionApproval", () => ({ SectionApproval: () => <p>approval</p> }));
vi.mock("../sections/useChannelTemplate", () => ({ useChannelTemplate: () => ({ save: h.templateSave, saving: false, query: { isPending: false }, view: { editable: true, template: { approver_ids: [] } } }) }));
vi.mock("@/shared/api/generated/marketing-workflows/marketing-workflows", () => ({
  useWorkflowChannel: () => ({ isPending: false, isError: false, data: detail }),
  useWorkflowSaveSetup: () => ({ mutate: (v: unknown, o: { onSuccess: () => void }) => { h.setupSave(v); o.onSuccess(); }, isPending: false }),
  useWorkflowNewFlow: () => ({ mutate: vi.fn(), isPending: false }),
  getWorkflowChannelQueryKey: () => ["c"], getWorkflowChannelsQueryKey: () => ["cs"],
}));
const fld = (key: string, label: string, kind: string, extra = {}) => ({ key, label, kind, options: [], default: null, required: false, note: "", when_in: [], ...extra });
const sec = (name: string, fields: object[] = [], values = {}) => ({ name, fields, values, editable: true, note: null });
const detail = {
  channel: { id: "c1", name: "Technical SEO and site fixes", category: "Organic and AEO", type_label: "Audit", feeds: [], fit: null, status: "active", status_label: "Active", status_reason: null, owner: null, approver: null, new_flow: false, editable: true, target_label: null },
  identity: { category: "Organic and AEO", category_default: "Organic and AEO", category_options: ["Organic and AEO"], motions: [], motions_default: [], motion_options: [] },
  sections: [sec("Identity"), sec("People"), sec("Workflow steps"), sec("Audit", [fld("property", "Search Console property", "text", { read_only: true, display: "sc-domain:beacon.li (from Connections)" }), fld("run", "Run", "dropdown", { options: [{ value: "weekly", label: "Weekly on Monday" }, { value: "monthly", label: "Monthly" }], default: "weekly" })])],
  preflight: [{ key: "pages", input: "Pages (the list to audit)", source: "Site map and Search Console pages", ready: "to_build" }],
  steps: [], steps_are_default: true, steps_note: "", missing_required: [], people: [{ id: "u1", name: "Vinay" }], statuses: [{ value: "active", label: "Active" }],
};
const show = (entry = "/c/c1") => render(<QueryClientProvider client={new QueryClient()}><MemoryRouter initialEntries={[entry]}><Routes><Route path="/c/:channelId" element={<ChannelSetupPage />} /></Routes></MemoryRouter></QueryClientProvider>);

describe("The audit type's page", () => {
  beforeEach(() => { Element.prototype.scrollIntoView = vi.fn(); vi.stubGlobal("IntersectionObserver", class { observe() { /* nothing */ } disconnect() { /* nothing */ } unobserve() { /* nothing */ } }); });
  afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

  it("stacks the Audit section with its read-only property and its preflight table, and lists it in the rail", () => {
    show();
    const audit = within(screen.getByRole("region", { name: "Audit" }));
    expect((audit.getByLabelText("Search Console property") as HTMLInputElement).readOnly).toBe(true);
    expect(audit.getByText("Pages (the list to audit)").closest("tr")).toHaveTextContent("To build");
    expect(within(screen.getByRole("navigation", { name: "Sections" })).getByRole("button", { name: "Audit" })).toBeTruthy();
  });

  it("a Summary link (?open=Audit) scrolls to the Audit section", () => {
    show("/c/c1?open=Audit");
    const scroll = Element.prototype.scrollIntoView as unknown as ReturnType<typeof vi.fn>;
    expect(scroll.mock.contexts[scroll.mock.contexts.length - 1]).toBe(document.getElementById("section-audit"));
  });

  it("editing the Run field enables the one Save and sends the section with the page's save", async () => {
    h.setupSave.mockClear();
    show();
    const save = screen.getByRole("button", { name: "Save setup" }) as HTMLButtonElement;
    expect(save.disabled).toBe(true);
    await userEvent.selectOptions(screen.getByLabelText("Run"), "monthly");
    expect(save.disabled).toBe(false);
    await userEvent.click(save);
    expect(h.setupSave.mock.calls[0][0].data.sections.Audit).toMatchObject({ run: "monthly" });
  });
});
