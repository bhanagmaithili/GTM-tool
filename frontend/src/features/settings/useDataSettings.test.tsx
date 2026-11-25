import { renderHook } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { SECTIONS } from "./sections";
import { searchSettings, settingsUrl } from "./settingsSearch";
import { useDataSettings } from "./useDataSettings";

const data = vi.hoisted(() => {
  const asked: string[] = [];
  const ask = (name: string, value: unknown) => (options: { query?: { enabled?: boolean } }) => {
    if (options?.query?.enabled) asked.push(name);
    return { data: options?.query?.enabled ? value : undefined };
  };
  return { asked, ask };
});
vi.mock("@/shared/api/generated/alerts/alerts", () => ({
  useGetAlertRules: data.ask("alerts", { rules: [{ key: "stall", label: "Deals over their stage limit", description: "Tells the AE.", fields: [{ key: "days", label: "Days", hint: "How long" }] }] }),
}));
vi.mock("@/shared/api/generated/prompts/prompts", () => ({
  useGetPrompts: data.ask("prompts", { prompts: [{ key: "reply", label: "Reply drafting", description: "How replies are written" }] }),
  useGetPromptLibrary: data.ask("library", { prompts: [{ title: "First touch", step: "Outreach", purpose: "The first email" }] }),
}));
vi.mock("@/shared/api/generated/settings/settings", () => ({
  getGetPipelineSettingsQueryKey: () => ["pipeline"],
  useGetPipelineSettings: data.ask("pipeline", { stages: [{ label: "Discovery" }] }),
  useListSettingFields: data.ask("fields", [{ section: "fields", entity: "prospect", field: "status", title: "Prospect status", description: "Where a prospect is", options: [{ label: "Not a fit" }] }]),
}));
vi.mock("@/shared/session/workspace", () => ({ WORKSPACE_HEADER: "X-Workspace" }));

describe("the settings that live in data", () => {
  it("asks for nothing until a search is open", () => {
    data.asked.length = 0;
    const { result } = renderHook(() => useDataSettings(SECTIONS, false));
    expect(data.asked).toEqual([]);
    expect(result.current.every((entry) => ["pipeline", "team", "reports"].includes(entry.section))).toBe(true);
  });

  it("finds fields, options, alert rules and settings, stages and prompts, each opening the right place", () => {
    const { result } = renderHook(() => useDataSettings(SECTIONS, true));
    // Two settings can share a name ("Not a fit" is a field option and an exclusion window), so a search can name the section it means.
    const find = (query: string, title: string, section?: string) => {
      const hit = searchSettings(SECTIONS, query, 40, result.current).find((item) => item.title === title && (!section || item.section.key === section));
      expect(hit, `${title} for "${query}"`).toBeDefined();
      return settingsUrl(hit!);
    };
    expect(find("not a fit", "Not a fit", "fields")).toBe("/settings/fields?field=prospect.status&find=not-a-fit&in=prospect-status");
    expect(find("prospect status", "Prospect status")).toBe("/settings/fields?field=prospect.status&find=prospect-status");
    expect(find("stage limit", "Deals over their stage limit")).toBe("/settings/alerts?find=deals-over-their-stage-limit");
    expect(find("stage limit days", "Days")).toBe("/settings/alerts?find=days&in=deals-over-their-stage-limit");
    expect(find("discovery", "Discovery")).toBe("/settings/pipeline?find=discovery&in=deal-stages");
    expect(find("reply drafting", "Reply drafting")).toBe("/settings/prompts?find=reply-drafting");
    expect(find("first touch", "First touch")).toBe("/settings/prompts?find=first-touch");
  });

  it("leaves out the data of a section the person cannot open", () => {
    const rep = SECTIONS.filter((section) => section.key !== "alerts");
    data.asked.length = 0;
    const { result } = renderHook(() => useDataSettings(rep, true));
    expect(result.current.some((entry) => entry.section === "alerts")).toBe(false);
    expect(data.asked).not.toContain("alerts");
    expect(data.asked).toContain("fields");
  });
});
