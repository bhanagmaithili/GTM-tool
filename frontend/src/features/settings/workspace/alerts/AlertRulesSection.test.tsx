import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { AlertRule, AlertRules, AlertRuleUpdate, MeRead } from "@/shared/api/generated/model";
import { TooltipProvider } from "@/shared/ui";
import { AlertRulesSection } from "./AlertRulesSection";

const RULE: AlertRule = {
  key: "pipeline_coverage_low", label: "Pipeline coverage", description: "When an AE's pipeline runs thin.", who: "The AE", enabled: true,
  settings: { from_day: 10, pace_line: 70 }, updated_by: null, updated_at: null,
  fields: [
    { key: "from_day", label: "Start checking on day", kind: "number", hint: null, unit: null, min: 1, max: 28 },
    { key: "pace_line", label: "When under", kind: "number", hint: null, unit: null, min: 10, max: 100 },
  ],
};
const view = vi.hoisted(() => ({ current: null as AlertRules | null }));
const pending = vi.hoisted(() => [] as { body: AlertRuleUpdate; resolve: () => void }[]);
const saveAlertRule = vi.hoisted(() =>
  vi.fn(
    (_key: string, body: AlertRuleUpdate) =>
      new Promise<AlertRules>((resolve) => {
        pending.push({ body, resolve: () => resolve({ ...(view.current as AlertRules), rules: [{ ...RULE, enabled: body.enabled, settings: body.settings ?? {} }] }) });
      }),
  ),
);
vi.mock("@/shared/api/generated/alerts/alerts", () => ({
  getGetAlertRulesQueryKey: () => ["/api/v2/alerts/rules"],
  useGetAlertRules: () => ({ data: view.current, isLoading: false, error: null }),
  saveAlertRule,
}));

const ME: MeRead = { id: "u1", email: "john@beacon.li", name: "John", role: "ae", is_admin: false, impersonated_by: null, capabilities: ["manage_alerts"], flags: [] };

describe("Alert rules", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    pending.length = 0;
    view.current = { rules: [RULE], people: [], can_edit: true };
  });

  it("keeps every quick change: each save carries the ones before it, in order", async () => {
    render(
      <QueryClientProvider client={new QueryClient()}>
        <TooltipProvider>
          <AlertRulesSection me={ME} canEdit />
        </TooltipProvider>
      </QueryClientProvider>,
    );

    fireEvent.change(screen.getByLabelText("Start checking on day"), { target: { value: "12" } });
    fireEvent.change(screen.getByLabelText("When under"), { target: { value: "60" } });
    // The second change waits for the first save, then goes with both.
    await act(async () => undefined);
    expect(saveAlertRule).toHaveBeenCalledTimes(1);
    expect(saveAlertRule.mock.calls[0][1].settings).toEqual({ from_day: 12, pace_line: 70 });
    await act(async () => pending[0].resolve());

    expect(saveAlertRule).toHaveBeenCalledTimes(2);
    expect(saveAlertRule.mock.calls[1][1].settings).toEqual({ from_day: 12, pace_line: 60 });
  });

  it("doesn't save again when leaving a box that didn't change", () => {
    render(
      <QueryClientProvider client={new QueryClient()}>
        <TooltipProvider>
          <AlertRulesSection me={ME} canEdit />
        </TooltipProvider>
      </QueryClientProvider>,
    );

    fireEvent.blur(screen.getByLabelText("Start checking on day"));

    expect(saveAlertRule).not.toHaveBeenCalled();
  });
});
