import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { ChannelTemplateOptions, TemplateStep, WorkflowChannelDetail } from "@/shared/api/generated/model";
import { AutomaticStep, automaticLine, isAutomatic } from "./AutomaticStep";
import { SectionSteps } from "./SectionSteps";

afterEach(cleanup);
const h = vi.hoisted(() => ({ view: undefined as unknown }));
vi.mock("./useChannelTemplate", () => ({ problem: (e: unknown) => String(e), useChannelTemplate: () => ({ query: { isPending: false, isError: false }, view: h.view, save: vi.fn(), saving: false }) }));
vi.mock("./AgentModeSwitch", () => ({ AgentModeSwitch: () => null }));

const options = { step_kinds: [{ value: "agent", label: "Agent step" }, { value: "approve", label: "Approve" }, { value: "review", label: "Review" }], who: [], agent_actions: [], starts: [{ value: "slot", label: "When the slot opens" }], dues: [{ value: "3", label: "3 business days before" }], agents: [{ value: "ai-drafter", label: "AI answers drafter", selectable: true, reason: null }], studio_agents: [], rounds: [], resubmits: [] } as unknown as ChannelTemplateOptions;
const step = (over: Partial<TemplateStep>) => ({ kind: "agent", who: "agent", enabled: true, offset_days: 0, ...over }) as TemplateStep;
const aeo = [step({ label: "Gap analysis", agent_action: "gap" }), step({ label: "Draft", agent_action: "draft" }), step({ kind: "review", label: "Author review", who: "person" }), step({ label: "Track results", agent_action: "none" })];
const seo = [step({ label: "Run the audit", agent_action: "audit" }), step({ kind: "review", label: "Triage findings", who: "person", person_id: null }), step({ label: "Fix", kind: "review", who: "person", person_id: null }), step({ label: "Re-check", agent_action: "none" })];
const data = (sections: unknown[] = []) => ({ channel: { id: "c1", owner: { id: "u1", name: "Vinay Appalla" } }, people: [{ id: "u1", name: "Vinay Appalla" }], sections }) as unknown as WorkflowChannelDetail;
const show = (steps: TemplateStep[], d: WorkflowChannelDetail) => { h.view = { editable: true, saved: true, allow_agent: true, template: { steps }, defaults: { steps }, options }; return render(<QueryClientProvider client={new QueryClient()}><SectionSteps data={d} readOnly={false} /></QueryClientProvider>); };

describe("automatic steps in the Workflow steps editor", () => {
  it("only an agent step whose who is agent and whose action is gap, audit or none is automatic", () => {
    expect([isAutomatic(step({ agent_action: "gap" })), isAutomatic(step({ agent_action: "audit" })), isAutomatic(step({ agent_action: "none" }))]).toEqual([true, true, true]);
    expect([isAutomatic(step({ agent_action: "draft" })), isAutomatic(step({ agent_action: null })), isAutomatic(step({ who: "person", agent_action: "none" })), isAutomatic(step({ kind: "review", agent_action: "none" }))]).toEqual([false, false, false, false]);
  });

  it("shows Gap analysis and Track results as Automatic with no person select, no agent chooser and no 'Required before drafting'; Draft keeps its agent chooser", () => {
    show(aeo, data());
    expect(within(screen.getByTestId("step-1-automatic")).getByText("Automatic")).toBeTruthy();
    expect(screen.queryByLabelText("Step 1 person")).toBeNull();
    expect(screen.queryByLabelText("Step 1 Studio agent")).toBeNull();
    expect(screen.getByTestId("step-4-automatic")).toBeTruthy();
    expect(screen.getByLabelText("Step 2 Studio agent")).toBeTruthy(); // Draft: the chooser stays
    expect(screen.getAllByText("Required before drafting")).toHaveLength(1); // only for the Draft step that has no agent yet
  });

  it("shows the audit steps with the Audit section's schedule: the audit on Weekly on Monday, the re-check on the next weekly run (Monthly follows the Run value)", () => {
    const audit = (run: string) => data([{ name: "Audit", fields: [], values: { run }, editable: true }]);
    const { unmount } = show(seo, audit("weekly"));
    expect(screen.getByTestId("step-1-automatic")).toHaveTextContent("Weekly on Monday");
    expect(screen.getByTestId("step-4-automatic")).toHaveTextContent("Next weekly run");
    unmount();
    show(seo, audit("monthly"));
    expect(screen.getByTestId("step-1-automatic")).toHaveTextContent("Monthly");
    expect(screen.getByTestId("step-4-automatic")).toHaveTextContent("Next monthly run");
  });

  it("a person step with no person named shows the channel owner's name instead of 'Person: owner'", () => {
    show(seo, data());
    const select = screen.getByLabelText("Step 2 person") as HTMLSelectElement;
    expect(within(select).getByText("Person: Vinay Appalla")).toBeTruthy();
    expect(within(select).queryByText("Person: owner")).toBeNull();
  });

  it("without a schedule an automatic step shows its own Starts and Due, else that it runs by itself", () => {
    expect(automaticLine({ agent_action: "none", starts: "slot", due: "3" }, options)).toBe("When the slot opens · 3 business days before");
    expect(automaticLine({ agent_action: "gap" }, options)).toBe("Runs by itself");
    expect(automaticLine({ agent_action: "audit" }, options, "monthly")).toBe("Monthly");
    render(<AutomaticStep step={step({ agent_action: "gap" })} n={1} options={options} />);
    expect(screen.getByTestId("step-1-automatic")).toHaveTextContent("AutomaticRuns by itself");
  });

  it("the real Technical SEO template: Triage findings and Fix (a person does them) show NO agent chooser and no 'Required before drafting'; Re-check (also an audit action) reads Next weekly run, not the schedule again", () => {
    const real = [step({ label: "Run the audit", agent_action: "audit" }), step({ label: "Triage findings", who: "person", agent_action: "none", person_id: null }), step({ label: "Fix", who: "person", agent_action: "none", person_id: null }), step({ label: "Re-check", agent_action: "audit" })];
    show(real, data([{ name: "Audit", fields: [], values: { run: "weekly" }, editable: true }]));
    expect(screen.getByTestId("step-1-automatic")).toHaveTextContent("Weekly on Monday");
    expect(screen.getByTestId("step-4-automatic")).toHaveTextContent("Next weekly run");
    for (const n of [2, 3]) {
      expect(screen.queryByLabelText(`Step ${n} Studio agent`)).toBeNull();
      expect(within(screen.getByLabelText(`Step ${n} person`)).getByText("Person: Vinay Appalla")).toBeTruthy();
    }
    expect(screen.queryByText("Required before drafting")).toBeNull();
  });

  it("a switched-off audit step does not make the next automatic step a 'next run'; only a draft step keeps the chooser among agent steps", () => {
    expect(automaticLine({ agent_action: "audit" }, options, "monthly", true)).toBe("Next monthly run");
    show([step({ label: "Run the audit", agent_action: "audit", enabled: false }), step({ label: "Re-check", agent_action: "audit" }), step({ label: "Draft", agent_action: "draft" })], data([{ name: "Audit", fields: [], values: { run: "weekly" }, editable: true }]));
    expect(screen.getByTestId("step-2-automatic")).toHaveTextContent("Weekly on Monday");
    expect(screen.getByLabelText("Step 3 Studio agent")).toBeTruthy();
  });
});
