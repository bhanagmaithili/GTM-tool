import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import { render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import type { AuditRow, PlanChannelRow } from "@/shared/api/generated/model";
import { AuditEditDialog } from "./AuditEditDialog";
import { ChannelDialog, effectLine } from "./ChannelDialogs";

const state = vi.hoisted(() => ({ admin: false, mutation: () => ({ mutate: () => undefined, isPending: false }) }));
vi.mock("@/shared/api/generated/marketing-control-panel/marketing-control-panel", () => ({
  useControlAddChannel: state.mutation, useControlChangeChannel: state.mutation, useControlSetChannelState: state.mutation, useControlSetChannelTarget: state.mutation, useEditAudit: state.mutation,
}));
vi.mock("@/shared/api/generated/team/team", () => ({ useListTeamMembers: () => ({ data: [{ id: "u1", name: "Harika" }] }) }));
vi.mock("@/shared/session/auth", () => ({ useAuth: () => ({ isAdmin: state.admin }) }));

const channel = {
  id: "c1", name: "Pillar pages (5)", motion_key: "be-found", motion_name: "Be found", owner: { id: "u1", name: "Harika" }, owner_note: null, rhythm: "1 a Week", target_count: 1, target_per: "week", target_label: "1 per week",
  works_in: "review_send", tool: "Framer", measured_by: "Non-brand clicks per page", state: "on_track", state_label: "On track", state_reason: null, approver: { id: "u9", name: "Raghav Kumar" }, approver_note: null,
  approval_chains: [{ kind: "page", kind_label: "Page", steps: [{ label: "Review", who: "Vinay Appalla", role_label: null, nobody: false, optional: false, stage: 1 }, { label: "Final", who: "Raghav Kumar", role_label: null, nobody: false, optional: false, stage: 1 }] }],
  live: { sequences: [{ name: "Pillar run", own_rhythm: "every week", follows_target: true }] },
} as unknown as PlanChannelRow;
const tools = [{ value: "Framer", label: "Framer" }, { value: "LinkedIn", label: "LinkedIn" }];
const measured = [{ value: "Non-brand clicks per page", label: "Non-brand clicks per page" }, { value: "Brevo", label: "Brevo" }];
const show = (c?: PlanChannelRow) => render(<QueryClientProvider client={new QueryClient()}><MemoryRouter><ChannelDialog channel={c} motionKey="be-found" states={[]} worksIn={[{ value: "review_send", label: "Review and send" }]} tools={tools} measured={measured} onClose={() => undefined} /></MemoryRouter></QueryClientProvider>);

describe("the one Edit channel form", () => {
  it("has no free-text Rhythm, does not let the name be typed, and says how often in one place with the sequence's own rhythm read-only beside it", () => {
    show(channel);
    expect(screen.queryByLabelText("Rhythm")).toBeNull();
    expect(screen.queryByRole("textbox", { name: "Channel" })).toBeNull();
    expect(screen.getByText("Pillar pages (5)", { selector: "span" })).toBeTruthy();
    expect(screen.getByLabelText("How many")).toBeTruthy();
    expect(screen.getByLabelText("Per")).toBeTruthy();
    expect(document.body.textContent).toContain("Sequence Pillar run: its own Repeats is every week; it follows this target while one is set.");
    expect(document.body.textContent).toContain("The sequence on this channel will draft 1 piece per week from its next run.");
  });

  it("keeps the rhythm words as a muted 'Plan says' line, read-only, until a target is set", () => {
    show({ ...channel, target_label: null, target_count: null, target_per: null } as unknown as PlanChannelRow);
    expect(document.body.textContent).toContain("Plan says: 1 a Week (kept as written; set a target above to schedule it).");
    expect(screen.queryByLabelText("Rhythm")).toBeNull();
  });

  it("shows the whole approval chain with a link to Approval settings instead of a single-name dropdown", () => {
    show(channel);
    expect(document.body.textContent).toContain("Vinay Appalla");
    expect(document.body.textContent).toContain("Raghav Kumar");
    expect(screen.getByRole("link", { name: "Change the chain in Approval settings" }).getAttribute("href")).toBe("/marketing/pieces?dialog=approvals");
    expect(screen.queryByLabelText("Approver")).toBeNull();
  });

  it("offers Tool and Measured by as lists, keeps a stored value that is not on the list, and types only after 'Something else'", () => {
    show({ ...channel, tool: "A tool typed long ago" } as PlanChannelRow);
    const tool = screen.getByLabelText("Tool") as HTMLSelectElement;
    expect([...tool.options].map((o) => o.text)).toEqual(expect.arrayContaining(["Not set", "Framer", "LinkedIn", "Something else (type it)"]));
    expect(screen.getByLabelText("Tool, typed")).toBeTruthy();  // the stored value stays visible
    expect(screen.queryByLabelText("Measured by, typed")).toBeNull();  // a listed value needs no typing
  });

  it("adding a channel still asks for a name, and says nothing is scheduled until there is a target", () => {
    show(undefined);
    expect(screen.getByRole("textbox", { name: "Channel" })).toBeTruthy();
    expect(document.body.textContent).toContain("No target is set, so nothing is scheduled from this channel.");
  });
});

describe("the line under the form", () => {
  it("says in words what the change does", () => {
    expect(effectLine("3", "week", channel)).toBe("The sequence on this channel will draft 3 pieces per week from its next run.");
    expect(effectLine("1", "once", channel)).toContain("one run, once");
    expect(effectLine("1", "", channel)).toBe("No target: each content sequence runs on its own Repeats.");
    expect(effectLine("2", "month", { ...channel, live: { sequences: [] } } as unknown as PlanChannelRow)).toContain("has no content sequence yet");
  });
});

describe("there is no page-wide edit mode", () => {
  it("the motion page has no Edit plan toggle, no Done editing and one Edit channel button per row", () => {
    const page = readFileSync(resolve(process.cwd(), "src/features/controlpanel/MotionPage.tsx"), "utf8");
    expect(page).not.toContain("Done editing");
    expect(page).not.toContain("Edit or reassign");
    expect(page).not.toContain('"Edit plan"');
    expect(page.match(/Edit channel<\/Button>/g)?.length).toBe(1);
    expect(page).toContain("Park or restart");
  });
});

describe("the audit edit form", () => {
  const audit = { key: "site_fix", name: "Site audit", kind: "studio", agent_id: "ab12cd34ef56", mode: "FULL", channel: "Technical SEO", enabled: true, schedule: "manual", schedule_day: null, owner_id: null } as unknown as AuditRow;
  const open = () => render(<QueryClientProvider client={new QueryClient()}><MemoryRouter><AuditEditDialog audit={audit} onClose={() => undefined} /></MemoryRouter></QueryClientProvider>);

  it("shows the agent id and the mode in words, not as boxes to type, for anyone who is not an admin", () => {
    state.admin = false;
    open();
    expect(screen.queryByText("Studio agent id")).toBeNull();
    expect(document.body.textContent).toContain("Runs with: the Studio agent an admin connected to this audit");
    expect(document.body.textContent).toContain("What it checks: Full check");
  });

  it("keeps the two boxes for an admin, labelled admins only", () => {
    state.admin = true;
    open();
    expect(screen.getByText("Studio agent id")).toBeTruthy();
    expect(document.body.textContent).toContain("Admins only");
  });
});
