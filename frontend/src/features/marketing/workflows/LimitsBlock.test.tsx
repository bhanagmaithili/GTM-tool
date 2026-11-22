import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import type { WorkflowChannelList, WorkflowTypeInfo } from "@/shared/api/generated/model";
import { ApiError } from "@/shared/api/http";
import { ChannelTypesView } from "./ChannelTypesView";
import { LimitsBlock } from "./LimitsBlock";
import { limitProblem } from "./limitsCheck";

const h = vi.hoisted(() => ({ rows: [] as unknown[], error: false, save: vi.fn(), reset: vi.fn(), success: vi.fn(() => "toast-1"), dismiss: vi.fn() }));
vi.mock("sonner", async (importOriginal) => ({ ...(await importOriginal<typeof import("sonner")>()), toast: Object.assign(vi.fn(), { success: h.success, dismiss: h.dismiss, error: vi.fn() }) }));
vi.mock("@/shared/session/me", () => ({ useMe: () => ({ data: { role: "ceo" } }) }));
vi.mock("@/shared/api/generated/marketing-workflows/marketing-workflows", () => ({
  useWorkflowLimits: () => ({ isPending: false, isError: h.error, data: h.error ? undefined : h.rows }),
  useWorkflowSaveLimit: () => ({ mutate: h.save, isPending: false }),
  useWorkflowResetLimit: () => ({ mutate: h.reset, isPending: false }),
  getWorkflowLimitsQueryKey: () => ["limits"],
  useWorkflowSpendCap: () => ({ isPending: false, isError: true, data: undefined }), useWorkflowSaveSpendCap: () => ({ mutate: vi.fn(), isPending: false }), useWorkflowResetSpendCap: () => ({ mutate: vi.fn(), isPending: false }), getWorkflowSpendCapQueryKey: () => ["spend-cap"], useWorkflowBrevoSender: () => ({ isPending: false, isError: true, data: undefined }), useWorkflowSaveBrevoSender: () => ({ mutate: vi.fn(), isPending: false }), getWorkflowBrevoSenderQueryKey: () => ["brevo"],
  useAgentDefaultsRead: () => ({ isPending: false, isError: true, data: undefined }), useAgentDefaultsSave: () => ({ mutate: vi.fn(), isPending: false }), useAgentDefaultsReset: () => ({ mutate: vi.fn(), isPending: false }), getAgentDefaultsReadQueryKey: () => ["ad"],
}));

const limit = (key: string, label: string, over: Record<string, unknown> = {}) => ({ type_key: key, label, min: 200, max: 120000, default_min: 200, default_max: 120000, overridden: false, ...over });
const wrap = (ui: React.ReactElement) => render(<QueryClientProvider client={new QueryClient()}><MemoryRouter>{ui}</MemoryRouter></QueryClientProvider>);
const reset = () => { h.success.mockClear(); h.dismiss.mockClear(); h.error = false; h.save.mockReset(); h.reset.mockReset(); h.rows = [limit("piece", "Piece"), limit("ai_answers", "AI answers", { max: 60000, default_max: 60000 }), limit("community_answer", "Community answer", { min: 20, max: 6000, default_min: 20, default_max: 6000 })]; };

describe("limitsCheck", () => {
  it("tells the same reasons as the server", () => {
    expect(limitProblem("200", "120000")).toBeNull();
    expect(limitProblem("500", "500")).toBe("The minimum must be smaller than the maximum.");
    expect(limitProblem("900", "100")).toBe("The minimum must be smaller than the maximum.");
    expect(limitProblem("-1", "100")).toBe("The minimum cannot be below 0.");
    expect(limitProblem("10", "1000001")).toBe("The maximum cannot be above 1,000,000 characters.");
    expect(limitProblem("1.5", "100")).toBe("Minimum and maximum must be whole numbers.");
    expect(limitProblem("", "100")).toBe("Minimum and maximum must be whole numbers.");
    expect(limitProblem("0", "1000000")).toBeNull();
  });
});

describe("Limits block", () => {
  it("shows the type's limits, the warnings-first wording and the default", () => {
    reset();
    wrap(<LimitsBlock typeKey="community_answer" />);
    expect(screen.getByText("A length outside these limits shows a warning on the piece; it does not block.")).toBeTruthy();
    expect((screen.getByLabelText("Minimum (characters)") as HTMLInputElement).value).toBe("20");
    expect((screen.getByLabelText("Maximum (characters)") as HTMLInputElement).value).toBe("6000");
    expect(screen.getByText(/Default: 20 to 6,000 characters\./)).toBeTruthy();
    expect((screen.getByRole("button", { name: "Save limits" }) as HTMLButtonElement).disabled).toBe(true); // nothing changed
    expect((screen.getByRole("button", { name: "Reset to default" }) as HTMLButtonElement).disabled).toBe(true); // already the default
  });

  it("refuses a bad pair on the spot with the reason and saves a good one with whole numbers", async () => {
    reset();
    wrap(<LimitsBlock typeKey="piece" />);
    const max = screen.getByLabelText("Maximum (characters)");
    await userEvent.clear(max);
    await userEvent.type(max, "100");
    expect(screen.getByRole("alert").textContent).toBe("The minimum must be smaller than the maximum.");
    expect((screen.getByRole("button", { name: "Save limits" }) as HTMLButtonElement).disabled).toBe(true);
    await userEvent.clear(max);
    await userEvent.type(max, "90000");
    expect(screen.queryByRole("alert")).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "Save limits" }));
    expect(h.save).toHaveBeenCalledTimes(1);
    expect(h.save.mock.calls[0][0]).toEqual({ typeKey: "piece", data: { min: 200, max: 90000 } });
  });

  it("shows the server's own reason when it refuses", async () => {
    reset();
    h.save.mockImplementation((_vars: unknown, options: { onError: (e: unknown) => void }) => options.onError(new ApiError(422, "Unprocessable", "The maximum cannot be above 1,000,000 characters.")));
    wrap(<LimitsBlock typeKey="piece" />);
    const max = screen.getByLabelText("Maximum (characters)");
    await userEvent.clear(max);
    await userEvent.type(max, "5000");
    await userEvent.click(screen.getByRole("button", { name: "Save limits" }));
    expect(screen.getByRole("alert").textContent).toBe("The maximum cannot be above 1,000,000 characters.");
  });

  it("takes the old saved note away when a new edit starts and when a save fails", async () => {
    reset();
    h.save.mockImplementationOnce((_vars: unknown, options: { onSuccess: () => void }) => options.onSuccess());
    wrap(<LimitsBlock typeKey="piece" />);
    const max = screen.getByLabelText("Maximum (characters)");
    await userEvent.clear(max);
    await userEvent.type(max, "90000");
    await userEvent.click(screen.getByRole("button", { name: "Save limits" }));
    expect(h.success).toHaveBeenCalledWith("Limits saved. Nothing was sent.");
    expect(h.dismiss).not.toHaveBeenCalled();
    await userEvent.type(max, "1"); // a new edit: the saved note goes
    expect(h.dismiss).toHaveBeenCalledWith("toast-1");
    h.save.mockImplementationOnce((_vars: unknown, options: { onSuccess: () => void }) => options.onSuccess());
    await userEvent.click(screen.getByRole("button", { name: "Save limits" }));
    expect(h.success).toHaveBeenCalledTimes(2); // saved again: a second note
    h.dismiss.mockClear();
    h.save.mockImplementationOnce((_vars: unknown, options: { onError: (e: unknown) => void }) => options.onError(new ApiError(422, "Unprocessable", "The minimum must be smaller than the maximum.")));
    await userEvent.click(screen.getByRole("button", { name: "Save limits" })); // a failed save: the old saved note goes, the reason shows
    expect(h.dismiss).toHaveBeenCalledWith("toast-1");
    expect(screen.getByRole("alert").textContent).toBe("The minimum must be smaller than the maximum.");
  });

  it("resets a changed type to its default", async () => {
    reset();
    h.rows = [limit("ai_answers", "AI answers", { min: 100, max: 5000, default_max: 60000, overridden: true })];
    wrap(<LimitsBlock typeKey="ai_answers" />);
    expect(screen.getByText(/Changed from the default\./)).toBeTruthy();
    await userEvent.click(screen.getByRole("button", { name: "Reset to default" }));
    expect(h.reset.mock.calls[0][0]).toEqual({ typeKey: "ai_answers" });
  });

  it("draws nothing for someone who is not a marketing admin (the limits call is refused)", () => {
    reset();
    h.error = true;
    wrap(<LimitsBlock typeKey="piece" />);
    expect(screen.queryByText("Limits")).toBeNull();
    expect(screen.queryByRole("button", { name: "Save limits" })).toBeNull();
  });
});

describe("Channel types: where the Limits block shows", () => {
  const type = (key: string, label: string, editable: boolean) => ({ key, label, unit: "a piece", sections: ["Identity"], steps: ["Draft"], editable, channels: 1 }) as unknown as WorkflowTypeInfo;
  const list = { categories: ["Content"], statuses: [], channels: [] } as unknown as WorkflowChannelList;

  it("shows under the three editable content types and under no other type", async () => {
    reset();
    const types = [type("piece", "Piece", true), type("community_answer", "Community answer", true), type("project", "Project", true), type("listing", "Listing", false)];
    wrap(<ChannelTypesView types={types} list={list} />);
    expect(screen.getByRole("region", { name: "Limits for Piece" })).toBeTruthy();
    for (const [name, shown] of [["Community answer", true], ["Project", false], ["Listing", false]] as const) {
      await userEvent.click(within(screen.getByRole("list", { name: "Channel types" })).getByRole("button", { name: new RegExp(`^${name}`) }));
      expect(screen.queryByText("Limits") !== null).toBe(shown);
    }
  });
});
