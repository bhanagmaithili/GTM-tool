import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import type { WorkflowField, WorkflowSection } from "@/shared/api/generated/model";
import { FieldInput, visible } from "./FieldInput";
import { agentActions, allowedOptions, sectionApplies } from "./visibility";

const opt = (value: string, disabled = false) => ({ value, label: value, disabled });
const profiles = { key: "profiles", label: "Allowed profiles", kind: "multi", options: [opt("Company page")], when: "destination", when_in: ["LinkedIn profile", "LinkedIn company page"] } as unknown as WorkflowField;
const mode = { key: "publish_mode", label: "Publish mode", kind: "dropdown", required: true, options: [opt("draft"), opt("hand_off"), opt("schedule", true), opt("auto", true)], options_by: "destination", options_map: { Framer: ["draft"], "LinkedIn company page": ["hand_off"] } } as unknown as WorkflowField;

afterEach(cleanup);

describe("a field shows only when it applies", () => {
  it("hides Allowed profiles for a Framer destination and shows them for a LinkedIn one", () => {
    expect(visible(profiles, { destination: "Framer" })).toBe(false);
    expect(visible(profiles, { destination: "LinkedIn company page" })).toBe(true);
    expect(visible(profiles, { destination: "LinkedIn profile" })).toBe(true);
    expect(visible(profiles, {})).toBe(false);
  });

  it("lists only the publish modes the destination supports, keeping the two greyed automatic modes", () => {
    expect(allowedOptions(mode, { destination: "Framer" }).map((o) => o.value)).toEqual(["draft", "schedule", "auto"]);
    expect(allowedOptions(mode, { destination: "LinkedIn company page" }).map((o) => o.value)).toEqual(["hand_off", "schedule", "auto"]);
    expect(allowedOptions(mode, {}).map((o) => o.value)).toEqual(["draft", "hand_off", "schedule", "auto"]); // no destination yet: nothing is taken away
  });

  it("renders the dropdown with only those options", () => {
    render(<FieldInput field={mode} value="draft" onChange={() => undefined} people={[]} siblings={{ destination: "Framer" }} />);
    expect(screen.getByRole("option", { name: "draft" })).toBeTruthy();
    expect(screen.queryByRole("option", { name: "hand_off" })).toBeNull();
  });

  it("a section that needs a Research step shows only with one, reading the template the way the server does", () => {
    const research = { name: "Research inputs", fields: [], editable: true, needs_step: "research" } as unknown as WorkflowSection;
    const plain = { name: "Content template", fields: [], editable: true } as unknown as WorkflowSection;
    expect(sectionApplies(research, [])).toBe(false);
    expect(sectionApplies(research, ["research", "draft"])).toBe(true);
    expect(sectionApplies(plain, [])).toBe(true);
    expect(agentActions([{ kind: "agent" }, { kind: "agent" }, { kind: "review" }])).toEqual(["research", "draft"]); // the last plain agent step drafts, an earlier one researches
    expect(agentActions([{ kind: "agent", agent_action: "draft" }, { kind: "agent" }])).toEqual(["draft", "research"]);
    expect(agentActions([{ kind: "agent" }, { kind: "review" }])).toEqual(["draft"]); // a lone agent step drafts: no Research section
    expect(agentActions([{ kind: "agent", agent_action: "research", enabled: false }, { kind: "agent" }])).toEqual(["draft"]); // a switched-off step does not count
  });
});
