import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { describe, expect, it, vi } from "vitest";

import type { WorkflowChannelDetail } from "@/shared/api/generated/model";
import { ApproveSetupButton } from "./ApproveSetupButton";
import { SectionApproval } from "./SectionApproval";
import { TemplateFields } from "./TemplateFields";
import { SectionPeople } from "./SectionPeople";
import { SectionSteps } from "./SectionSteps";

const h = vi.hoisted(() => ({ role: "ceo", agent: vi.fn(), view: null as unknown, save: vi.fn(), approve: vi.fn(), setup: vi.fn() }));
vi.mock("@/shared/session/me", () => ({ useMe: () => ({ data: { role: h.role, is_admin: false, capabilities: h.role === "marketing_head" ? ["marketing_admin"] : [] } }) }));
vi.mock("@/shared/api/generated/marketing-workflows/marketing-workflows", () => ({
  useWorkflowTemplate: () => ({ isPending: false, isError: false, data: h.view }),
  useWorkflowSaveTemplate: () => ({ mutate: h.save, isPending: false }),
  useWorkflowApproveTemplate: () => ({ mutate: h.approve, isPending: false }),
  useWorkflowAgentMode: () => ({ mutate: h.agent, isPending: false }),
  useWorkflowSaveSetup: () => ({ mutate: h.setup, isPending: false }),
  getWorkflowTemplateQueryKey: () => ["t"], getWorkflowChannelQueryKey: () => ["c"], getWorkflowChannelsQueryKey: () => ["cs"],
}));

const steps = [{ kind: "theme_request", label: "Topic", offset_days: 0 }, { kind: "agent", label: "Draft", offset_days: 1 }, { kind: "approve", label: "Approval", offset_days: 3 }];
const options = { step_kinds: [{ value: "theme_request", label: "Ask for the theme" }, { value: "agent", label: "Agent step" }, { value: "review", label: "Review" }, { value: "approve", label: "Approve" }, { value: "publish", label: "Publish" }],
  rhythms: [{ value: "weekly", label: "Every week" }, { value: "custom", label: "Every N days" }], motions: [{ value: "M1 Enterprise", label: "M1 Enterprise" }, { value: "M3 SI Partner Suite", label: "M3 SI Partner Suite" }], piece_kinds: [{ value: "post", label: "Social post" }], studio_agents: [], agents: [{ value: "stub (test)", label: "Stub agent (test)", selectable: true, reason: null }, { value: "longform", label: "Long-form drafter", selectable: false, reason: "Slot not set up" }], who: [{ value: "agent", label: "Agent" }, { value: "person", label: "A person" }], agent_actions: [{ value: "draft", label: "Write a draft from the brief" }], starts: [{ value: "slot", label: "When the slot opens" }, { value: "fixed", label: "On a fixed day before the publish date" }], dues: [{ value: "3", label: "3 business days before" }], rounds: [{ value: "2", label: "2" }, { value: "3", label: "3" }], resubmits: [{ value: "back", label: "Straight back" }] };
const view = (over = {}) => ({ channel_id: "c1", channel_name: "Blog", new_flow: false, editable: true, saved: true, template: { piece_kind: "post", rhythm: "weekly", approver_ids: [], steps }, defaults: { piece_kind: "post", rhythm: "weekly", approver_ids: [], steps: steps.slice(0, 1) }, options, approval: { status: "not_approved" }, ...over });
const data = { channel: { id: "c1", template_ready: true, template_gaps: [] }, people: [{ id: "u1", name: "Harika" }, { id: "u2", name: "Raghav" }], sections: [] } as unknown as WorkflowChannelDetail;
const wrap = (ui: React.ReactElement) => render(<QueryClientProvider client={new QueryClient()}>{ui}</QueryClientProvider>);

describe("Channel template sections", () => {
  it("steps: edits a step, clears the approver when the kind changes, adds a step and saves the whole template", async () => {
    h.view = view({ template: { piece_kind: "post", rhythm: "weekly", approver_ids: ["u2"], persona: "VP", steps: [...steps.slice(0, 2), { kind: "approve", label: "Approval", offset_days: 3, approver_id: "u2" }] } });
    h.save.mockClear();
    wrap(<SectionSteps data={data} readOnly={false} />);
    expect((screen.getByLabelText("Step 3 approver") as HTMLSelectElement).value).toBe("u2");
    expect(screen.queryByLabelText("Step 1 approver")).toBeNull(); // only on an approve step
    expect(screen.getByLabelText("Step 2 Studio agent")).toBeTruthy(); // only on an agent step
    await userEvent.selectOptions(screen.getByLabelText("Step 3 kind"), "review");
    expect(screen.queryByLabelText("Step 3 approver")).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "Add a step" }));
    await userEvent.click(screen.getByRole("button", { name: "Save steps" }));
    const sent = h.save.mock.calls[0][0].data;
    expect(sent.persona).toBe("VP"); // the rest of the template goes along
    expect(sent.steps).toHaveLength(4);
    expect(sent.steps[2]).toMatchObject({ kind: "review", approver_id: null });
  });

  it("steps: offers every spec field, the send-back fields only on an approve step, and keeps send-backs pointing at the right step when one is removed", async () => {
    h.view = view({ template: { piece_kind: "post", rhythm: "weekly", approver_ids: [], steps: [{ kind: "agent", label: "Draft" }, { kind: "review", label: "Review" }, { kind: "approve", label: "Approval", send_back_to: 2 }] } });
    h.save.mockClear();
    wrap(<SectionSteps data={data} readOnly={false} />);
    expect(screen.getByLabelText("Step 3 person")).toBeTruthy();
    expect(screen.queryByLabelText("Step 3 starts")).toBeNull(); // the advanced controls are under More, closed by default
    await userEvent.click(screen.getByRole("button", { name: "Step 3 more" }));
    for (const field of ["who does it", "what the agent does", "starts", "due"]) expect(screen.getByLabelText(`Step 3 ${field}`)).toBeTruthy();
    expect(screen.getByLabelText("Add to step 3 tell when done")).toBeTruthy();
    expect(screen.getByLabelText("Step 3 send back to")).toBeTruthy();
    expect(screen.getByText(/Comment required when sent back/)).toBeTruthy(); // kept with If sent back
    expect(screen.queryByLabelText("Step 3 rounds allowed")).toBeNull(); // Rounds and When resubmitted are hidden until built
    expect(screen.queryByLabelText("Step 3 when resubmitted")).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "Step 1 more" }));
    await userEvent.selectOptions(screen.getByLabelText("Step 1 who does it"), "agent");
    await userEvent.click(screen.getByRole("button", { name: "Remove step 1" })); // the send-back to step 2 now points at step 1
    await userEvent.click(screen.getByRole("button", { name: "Save steps" }));
    const sent = h.save.mock.calls[0][0].data.steps;
    expect(sent).toHaveLength(2);
    expect(sent[1]).toMatchObject({ kind: "approve", send_back_to: 1 });
  });

  it("steps: an agent step with no agent chosen says Choose an agent and Required before drafting, never the existing agent", () => {
    h.view = view();
    wrap(<SectionSteps data={data} readOnly={false} />);
    const select = screen.getByLabelText("Step 2 Studio agent") as HTMLSelectElement;
    expect(select.options[0].textContent).toBe("Choose an agent");
    expect(document.body.textContent).toContain("Required before drafting");
    expect(document.body.textContent).not.toMatch(/existing/i);
  });

  it("steps: read-only for someone who may not edit, with no buttons", () => {
    h.view = view();
    wrap(<SectionSteps data={data} readOnly />);
    expect(screen.queryByRole("button", { name: "Save steps" })).toBeNull();
    expect((screen.getByLabelText("Step 1 kind") as HTMLSelectElement).disabled).toBe(true);
  });

  it("Motion (set once, under Identity) is a dropdown of the sales motions; an M token in an old text selects its option and a marketing motion shows Choose a motion", async () => {
    h.view = view({ template: { piece_kind: "post", rhythm: "weekly", approver_ids: [], motion: "M3 - SI partner leads", steps } });
    const patch = vi.fn();
    const a = wrap(<TemplateFields channelId="c1" which={["motion"]} readOnly={false} onPatch={patch} />);
    const select = screen.getByLabelText("Motion") as HTMLSelectElement;
    expect(select.tagName).toBe("SELECT");
    expect(select.value).toBe("M3 SI Partner Suite");
    await userEvent.selectOptions(select, "M1 Enterprise");
    expect(last(patch)).toEqual({ template: { motion: "M1 Enterprise" } }); // reported to the page's one Save, stored as the token with its label
    a.unmount();
    h.view = view({ motion_defaulted: true, template: { piece_kind: "post", rhythm: "weekly", approver_ids: [], motion: "M1 Enterprise", steps } }); // the server shows the default M1 for an older text such as "Be there"
    const b = wrap(<TemplateFields channelId="c1" which={["motion"]} readOnly={false} onPatch={vi.fn()} />);
    expect((screen.getByLabelText("Motion") as HTMLSelectElement).value).toBe("M1 Enterprise");
    expect(screen.getByTestId("motion-default-note").textContent).toBe("Default, saved on the next Save.");
    b.unmount();
    h.view = view({ template: { piece_kind: "post", rhythm: "weekly", approver_ids: [], steps } }); // an empty motion has no default: a person chooses
    wrap(<TemplateFields channelId="c1" which={["motion"]} readOnly={false} onPatch={vi.fn()} />);
    expect((screen.getByLabelText("Motion") as HTMLSelectElement).options[0].textContent).toBe("Choose a motion");
    expect(screen.queryByTestId("motion-default-note")).toBeNull();
  });

  it("a saved motion in the old words (Be there) shows as needing M1 to M5 and is not rewritten", () => {
    h.view = view({ template: { piece_kind: "post", rhythm: "weekly", approver_ids: [], motion: "Be there", steps } });
    const patch = vi.fn();
    wrap(<TemplateFields channelId="c1" which={["motion"]} readOnly={false} onPatch={patch} />);
    const select = screen.getByLabelText("Motion") as HTMLSelectElement;
    expect(select.value).toBe("");
    expect(select.options[0].textContent).toBe("Needs M1 to M5 (saved: Be there)");
    expect(last(patch)).toBeNull(); // nothing is rewritten until a person picks
  });

  it("the Internal chat space name is one field, typed under Destination and publishing, with no default; People no longer has Motion or a chat space", async () => {
    h.view = view();
    const patch = vi.fn();
    const a = wrap(<TemplateFields channelId="c1" which={["internal_chat_space"]} readOnly={false} onPatch={patch} />);
    expect((screen.getByLabelText("Internal chat space (name only)") as HTMLInputElement).value).toBe("");
    await userEvent.type(screen.getByLabelText("Internal chat space (name only)"), "Employee advocacy");
    expect(last(patch)).toEqual({ template: { internal_chat_space: "Employee advocacy" } });
    a.unmount();
    wrap(<SectionPeople data={data} readOnly={false} />);
    expect(screen.queryByLabelText("Motion")).toBeNull();
    expect(screen.queryByLabelText("Internal chat space (name only)")).toBeNull();
    expect(screen.getByLabelText("Reader (default)")).toBeTruthy(); // persona and reader are one field
    expect(screen.queryByLabelText("Persona")).toBeNull();
  });

  it("people: saves author, persona and rhythm with the template's steps", async () => {
    h.view = view();
    h.save.mockClear();
    wrap(<SectionPeople data={data} readOnly={false} />);
    await userEvent.selectOptions(screen.getByLabelText("Author"), "u1");
    await userEvent.type(screen.getByLabelText("Reader (default)"), "CTOs");
    await userEvent.selectOptions(screen.getByLabelText("Rhythm"), "custom");
    await userEvent.type(screen.getByLabelText("Days between periods"), "10");
    await userEvent.click(screen.getByRole("button", { name: "Save people" }));
    expect(h.save.mock.calls[0][0].data).toMatchObject({ owner_id: "u1", persona: "CTOs", rhythm: "custom", interval_days: 10, steps });
  });

  it("approval: an audit that was never saved can be approved in one click (its default steps are its only steps)", () => {
    h.view = view({ saved: false });
    const audit = { ...data, type: { key: "audit" }, channel: { id: "c1", template_ready: true, template_gaps: [] } } as unknown as WorkflowChannelDetail;
    wrap(<SectionApproval data={audit} readOnly={false} />);
    expect((screen.getByRole("button", { name: "Approve setup" }) as HTMLButtonElement).disabled).toBe(false);
    expect(screen.queryByTestId("approve-reason")).toBeNull();
  });

  it("approval: Approve setup for a saved setup, who and when once approved, and a prompt when changed since", async () => {
    h.view = view();
    h.approve.mockClear();
    const incomplete = { ...data, channel: { id: "c1", template_ready: false, template_gaps: ["approver", "output goal"] } } as unknown as WorkflowChannelDetail;
    const first = wrap(<SectionApproval data={incomplete} readOnly={false} />);
    expect((screen.getByRole("button", { name: "Approve setup" }) as HTMLButtonElement).disabled).toBe(true); // always there, greyed with the reason
    expect(screen.getByTestId("approve-reason").textContent).toBe("Add: approver, output goal.");
    first.unmount();
    h.view = view({ saved: false });
    const unsaved = wrap(<SectionApproval data={{ ...incomplete, channel: { id: "c1", template_ready: false, template_gaps: ["owner"] } } as unknown as WorkflowChannelDetail} readOnly={false} />);
    expect((screen.getByRole("button", { name: "Approve setup" }) as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getByTestId("approve-reason").textContent).toContain("Save the people and steps first. Add: owner");
    unsaved.unmount();
    h.view = view();
    const { unmount } = wrap(<SectionApproval data={data} readOnly={false} />);
    await userEvent.click(screen.getByRole("button", { name: "Approve setup" }));
    expect(h.approve.mock.calls[0][0]).toEqual({ channelId: "c1", data: { approved: true } });
    unmount();
    h.view = view({ approval: { status: "approved", approved_by: { id: "u2", name: "Raghav" }, approved_at: "2026-11-21T20:00:00" } });
    const second = wrap(<SectionApproval data={data} readOnly={false} />);
    expect(document.body.textContent).toContain("Approved by Raghav");
    h.approve.mockClear();
    await userEvent.click(screen.getByRole("button", { name: "Withdraw approval" }));
    expect(h.approve).not.toHaveBeenCalled(); // the click alone only asks
    expect(screen.getByText("Nothing is started.")).toBeTruthy();
    await userEvent.click(screen.getByRole("button", { name: "Withdraw" }));
    expect(h.approve.mock.calls[0][0]).toEqual({ channelId: "c1", data: { approved: false } });
    second.unmount();
    h.view = view({ saved: true, approval: { status: "not_approved", changed_since: true } });
    wrap(<SectionApproval data={data} readOnly={false} />);
    expect(document.body.textContent).toContain("needs approving again");
    expect(screen.getByText("Needs approval again")).toBeTruthy();
    h.view = view({ saved: false });
  });
});

describe("Channel template sections: a project", () => {
  it("steps: offers no agent kind, Studio agent or agent action when the type has people steps only", async () => {
    h.view = view({ allow_agent: false, template: { piece_kind: "post", rhythm: "once", approver_ids: [], steps: [{ kind: "theme_request", label: "Specify" }, { kind: "review", label: "Build" }, { kind: "approve", label: "Approval" }] } });
    wrap(<SectionSteps data={data} readOnly={false} />);
    const kinds = Array.from((screen.getByLabelText("Step 2 kind") as HTMLSelectElement).options).map((o) => o.value);
    expect(kinds).not.toContain("agent");
    expect(screen.queryByLabelText("Step 2 Studio agent")).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "Step 2 more" }));
    expect(screen.queryByLabelText("Step 2 what the agent does")).toBeNull();
    expect(screen.getByLabelText("Step 2 who does it")).toBeTruthy();
    await userEvent.click(screen.getByRole("button", { name: "Add a step" }));
    expect((screen.getByLabelText("Step 4 kind") as HTMLSelectElement).value).toBe("review"); // a new step is a person step
  });
});

const last = (fn: { mock: { calls: unknown[][] } }) => fn.mock.calls[fn.mock.calls.length - 1]?.[0] as never;

describe("One save: sections report their pending change instead of saving", () => {
  it("people and steps report a patch up, hide their own Save buttons, and drop the draft when resetKey changes", async () => {
    h.view = view();
    const people = vi.fn();
    const steps = vi.fn();
    const a = wrap(<SectionPeople data={data} readOnly={false} onPatch={people} resetKey={0} />);
    expect(screen.queryByRole("button", { name: "Save people" })).toBeNull();
    await userEvent.type(screen.getByLabelText("Reader (default)"), "CTOs");
    expect(last(people)).toMatchObject({ template: { persona: "CTOs", rhythm: "weekly" } });
    a.rerender(<QueryClientProvider client={new QueryClient()}><SectionPeople data={data} readOnly={false} onPatch={people} resetKey={1} /></QueryClientProvider>);
    expect(last(people)).toBeNull(); // Cancel: nothing pending
    expect((screen.getByLabelText("Reader (default)") as HTMLInputElement).value).toBe("");
    a.unmount();
    wrap(<SectionSteps data={data} readOnly={false} onPatch={steps} />);
    expect(screen.queryByRole("button", { name: "Save steps" })).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "Add a step" }));
    expect((last(steps) as unknown as { template: { steps: unknown[] } }).template.steps).toHaveLength(4);
  });
});

describe("ApproveSetupButton", () => {
  it("renders nothing for someone who is not a marketing admin", () => {
    h.view = view();
    h.role = "marketing";
    wrap(<ApproveSetupButton data={data} />);
    h.role = "ceo";
    expect(screen.queryByRole("button", { name: "Approve setup" })).toBeNull();
  });
});

describe("Saved, not active yet", () => {
  it("steps: the controls nothing reads yet carry the muted tag, the working ones do not", async () => {
    h.view = view();
    wrap(<SectionSteps data={data} readOnly={false} />);
    await userEvent.click(screen.getByRole("button", { name: "Step 3 more" }));
    const tags = screen.getAllByText("Saved, not active yet");
    expect(tags.length).toBeGreaterThanOrEqual(3); // who, agent does, tell when done's send-back, rounds, resubmit, comment
    expect(screen.getByLabelText("Step 3 starts").closest("span.inline-flex")).toBeNull(); // timing is read now: Starts and Due carry no tag
    expect(screen.getByLabelText("Step 3 due").closest("span.inline-flex")).toBeNull();
    expect(screen.getByLabelText("Step 3 who does it").closest("span.inline-flex")?.textContent).toContain("Saved, not active yet");
    expect(screen.getByLabelText("Step 3 person").parentElement?.textContent ?? "").not.toContain("Saved, not active yet");
    expect(screen.queryByLabelText("Step 3 start days before publish")).toBeNull();
    await userEvent.selectOptions(screen.getByLabelText("Step 3 starts"), "fixed");
    await userEvent.type(screen.getByLabelText("Step 3 start days before publish"), "7"); // a fixed start takes a number of days before the publish date
  });
});


describe("Agent mode switch", () => {
  it("shows Test and Live to a marketing admin, calls the switch, shows a refusal's reason, and is absent for others and for a project", async () => {
    h.view = view({ template: { piece_kind: "post", rhythm: "weekly", approver_ids: [], agent_mode: "test", steps } });
    h.agent.mockReset().mockImplementation((_: unknown, handlers: { onError: (e: unknown) => void }) => handlers.onError(new Error("These agents are not set up and enabled in Studio yet: longform. Nothing was changed.")));
    const first = wrap(<SectionSteps data={data} readOnly={false} />);
    expect(screen.getByRole("radio", { name: "Test (stub)" }).getAttribute("aria-checked")).toBe("true");
    await userEvent.click(screen.getByRole("radio", { name: "Live agents" }));
    expect(h.agent.mock.calls[0][0]).toEqual({ channelId: "c1", data: { mode: "live" } });
    expect((screen.getByLabelText("Step 2 Studio agent") as HTMLSelectElement).querySelector('option[value="longform"]')?.hasAttribute("disabled")).toBe(true); // an agent whose slot is not set up is greyed with its reason
    first.unmount();
    h.role = "marketing";
    const second = wrap(<SectionSteps data={data} readOnly={false} />);
    h.role = "ceo";
    expect(screen.queryByRole("radio", { name: "Live agents" })).toBeNull(); // admins only
    second.unmount();
    h.view = view({ allow_agent: false, template: { piece_kind: "post", rhythm: "once", approver_ids: [], steps } });
    wrap(<SectionSteps data={data} readOnly={false} />);
    expect(screen.queryByRole("radio", { name: "Live agents" })).toBeNull(); // a project has no agents and no switch
  });
  it("shows the read-only preflight: per stage the agent and Real / Stub / None, before Live is pressed", () => {
    h.view = view({ agent_preflight: [{ stage: "research", label: "Research", agent: "stub (test)", kind: "stub" }, { stage: "draft", label: "Draft", agent: "social-drafter", kind: "real" }, { stage: "package", label: "Package", agent: null, kind: "none" }, { stage: "research", label: "Research", agent: null, kind: "by_hand" }], template: { piece_kind: "post", rhythm: "weekly", approver_ids: [], agent_mode: "test", steps } });
    wrap(<SectionSteps data={data} readOnly={false} />);
    const list = screen.getByTestId("agent-preflight");
    expect(list.textContent).toContain("What Live would run");
    expect(list.textContent).toContain("Researchstub (test)Stub");
    expect(list.textContent).toContain("Draftsocial-drafterReal");
    expect(list.textContent).toContain("PackageNo agent named: refusedNone");
    expect(list.textContent).toContain("ResearchDone by handBy hand"); // a stage the plan leaves to a person on purpose is neutral, not refused
  });
  it("a marketing admin who is not the CEO sees the control disabled with the reason on test, and can still put a live channel back on test", async () => {
    h.role = "marketing_head";
    h.view = view({ template: { piece_kind: "post", rhythm: "weekly", approver_ids: [], agent_mode: "test", steps } });
    const first = wrap(<SectionSteps data={data} readOnly={false} />);
    expect((screen.getByRole("radio", { name: "Live agents" }) as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getByTestId("agent-mode-ceo").textContent).toBe("Only the CEO plugs in live agents.");
    first.unmount();
    h.view = view({ template: { piece_kind: "post", rhythm: "weekly", approver_ids: [], agent_mode: "live", steps } });
    h.agent.mockReset();
    wrap(<SectionSteps data={data} readOnly={false} />);
    await userEvent.click(screen.getByRole("radio", { name: "Test (stub)" }));
    expect(h.agent.mock.calls[0][0]).toEqual({ channelId: "c1", data: { mode: "test" } });
    h.role = "ceo";
  });
});
