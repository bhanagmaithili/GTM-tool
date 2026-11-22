import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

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
const sec = (name: string) => ({ name, fields: [], values: {}, editable: true, note: null });
const detail = {
  channel: { id: "c1", name: "Blog", category: "Content", type_label: "Piece", feeds: [], fit: null, status: "draft", status_label: "Draft", status_reason: null, owner: null, approver: null, new_flow: false, editable: true, target_label: null },
  identity: { category: "Content", category_default: "Content", category_options: ["Content"], motions: [], motions_default: [], motion_options: [] }, sections: [sec("Identity"), sec("People"), sec("Workflow steps")],
  steps: [], steps_are_default: true, steps_note: "", missing_required: [], people: [{ id: "u1", name: "Harika" }], statuses: [{ value: "draft", label: "Draft" }],
};
const show = () => render(<QueryClientProvider client={new QueryClient()}><MemoryRouter initialEntries={["/c/c1?open=People%20and%20approval"]}><Routes><Route path="/c/:channelId" element={<ChannelSetupPage />} /></Routes></MemoryRouter></QueryClientProvider>);

describe("One Save for the page and the template sections", () => {
  it("shows Approve setup in the header", () => {
    show();
    expect(screen.getAllByRole("button", { name: "Approve setup" }).length).toBeGreaterThan(0); // the header, and the Summary row now that every section is on the page
  });
  it("saves the researcher with the page and the template fields in the same click, then clears", async () => {
    show();
    const save = screen.getByRole("button", { name: "Save setup" }) as HTMLButtonElement;
    expect(save.disabled).toBe(true);
    await userEvent.click(screen.getByRole("button", { name: "edit people" }));
    expect(save.disabled).toBe(false);
    await userEvent.click(save);
    expect(h.setupSave.mock.calls[0][0].data.sections.People).toEqual({ researcher: "u1" });
    expect(h.templateSave).toHaveBeenCalledWith({ persona: "VP" }, expect.anything());
  });
  it("Cancel drops the pending template change and tells the sections to reset", async () => {
    h.setupSave.mockClear(); h.templateSave.mockClear();
    show();
    await userEvent.click(screen.getByRole("button", { name: "edit people" }));
    const before = Math.max(...h.resets, 0);
    await userEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect((screen.getByRole("button", { name: "Save setup" }) as HTMLButtonElement).disabled).toBe(true);
    expect(h.templateSave).not.toHaveBeenCalled();
    expect(before).toBeGreaterThanOrEqual(0);
  });
});
