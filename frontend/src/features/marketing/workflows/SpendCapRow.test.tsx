import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { describe, expect, it, vi } from "vitest";

import { ApiError } from "@/shared/api/http";
import { SpendCapRow } from "./SpendCapRow";
import { capProblem } from "./spendCapCheck";

const h = vi.hoisted(() => ({ role: "ceo", row: undefined as unknown, error: false, save: vi.fn(), reset: vi.fn(), success: vi.fn(() => "toast-1"), dismiss: vi.fn() }));
vi.mock("sonner", async (importOriginal) => ({ ...(await importOriginal<typeof import("sonner")>()), toast: Object.assign(vi.fn(), { success: h.success, dismiss: h.dismiss, error: vi.fn() }) }));
vi.mock("@/shared/session/me", () => ({ useMe: () => ({ data: { role: h.role } }) }));
vi.mock("@/shared/api/generated/marketing-workflows/marketing-workflows", () => ({
  useWorkflowSpendCap: () => ({ isPending: false, isError: h.error, data: h.error ? undefined : h.row }),
  useWorkflowSaveSpendCap: () => ({ mutate: h.save, isPending: false }),
  useWorkflowResetSpendCap: () => ({ mutate: h.reset, isPending: false }),
  getWorkflowSpendCapQueryKey: () => ["spend-cap"],
}));

const cap = (over: Record<string, unknown> = {}) => ({ cap_usd: 0, default_cap_usd: 0, overridden: false, estimate_usd: 0.5, counted_today_usd: 0, ...over });
const start = (over: Record<string, unknown> = {}) => { h.role = "ceo"; h.success.mockClear(); h.dismiss.mockClear(); h.error = false; h.save.mockReset(); h.reset.mockReset(); h.row = cap(over); };
const wrap = () => render(<QueryClientProvider client={new QueryClient()}><SpendCapRow /></QueryClientProvider>);

describe("capProblem", () => {
  it("tells the same reasons as the server", () => {
    expect(capProblem("0")).toBeNull();
    expect(capProblem("2.5")).toBeNull();
    expect(capProblem("10000")).toBeNull();
    expect(capProblem("-1")).toBe("The daily cap cannot be below 0.");
    expect(capProblem("10001")).toBe("The daily cap cannot be above $10,000.");
    expect(capProblem("abc")).toBe("The daily cap must be a number of US dollars.");
    expect(capProblem("")).toBe("The daily cap must be a number of US dollars.");
    expect(capProblem("1.234")).toBe("The daily cap must be a number of US dollars.");
  });
});

describe("Spend cap row", () => {
  it("shows the default of 0, what it means, and what is counted today", () => {
    start({ counted_today_usd: 1.25 });
    wrap();
    expect(screen.getByText("New-flow agent spend cap (USD per day)")).toBeTruthy();
    expect(screen.getByText(/0 means no real agent call is allowed/)).toBeTruthy();
    expect((screen.getByLabelText("Daily cap (USD)") as HTMLInputElement).value).toBe("0");
    expect(screen.getByText(/Default: \$0\.00\. Counted today: \$1\.25/)).toBeTruthy();
    expect((screen.getByRole("button", { name: "Save cap" }) as HTMLButtonElement).disabled).toBe(true); // nothing changed
    expect((screen.getByRole("button", { name: "Reset to default" }) as HTMLButtonElement).disabled).toBe(true); // already the default
  });

  it("refuses a bad value on the spot and saves a good one as a number", async () => {
    start();
    wrap();
    const input = screen.getByLabelText("Daily cap (USD)");
    await userEvent.clear(input);
    await userEvent.type(input, "-3");
    expect(screen.getByRole("alert").textContent).toBe("The daily cap cannot be below 0.");
    expect((screen.getByRole("button", { name: "Save cap" }) as HTMLButtonElement).disabled).toBe(true);
    await userEvent.clear(input);
    await userEvent.type(input, "2.5");
    expect(screen.queryByRole("alert")).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "Save cap" }));
    expect(h.save.mock.calls[0][0]).toEqual({ data: { cap_usd: 2.5 } });
  });

  it("shows the server's own reason when it refuses, and drops the old saved note on a new edit", async () => {
    start();
    h.save.mockImplementationOnce((_v: unknown, o: { onSuccess: () => void }) => o.onSuccess());
    wrap();
    const input = screen.getByLabelText("Daily cap (USD)");
    await userEvent.clear(input);
    await userEvent.type(input, "5");
    await userEvent.click(screen.getByRole("button", { name: "Save cap" }));
    expect(h.success).toHaveBeenCalledWith("Spend cap saved. Nothing was sent.");
    await userEvent.type(input, "0");
    expect(h.dismiss).toHaveBeenCalledWith("toast-1");
    h.save.mockImplementationOnce((_v: unknown, o: { onError: (e: unknown) => void }) => o.onError(new ApiError(422, "Unprocessable", "The daily cap cannot be above $10,000.")));
    await userEvent.click(screen.getByRole("button", { name: "Save cap" }));
    expect(screen.getByRole("alert").textContent).toBe("The daily cap cannot be above $10,000.");
  });

  it("resets a changed cap to the default of 0", async () => {
    start({ cap_usd: 4, overridden: true });
    wrap();
    expect(screen.getByText(/Changed from the default\./)).toBeTruthy();
    await userEvent.click(screen.getByRole("button", { name: "Reset to default" }));
    expect(h.reset).toHaveBeenCalledTimes(1);
  });

  it("draws nothing for someone who is not a marketing admin (the call is refused)", () => {
    start();
    h.error = true;
    const { container } = wrap();
    expect(container.textContent).toBe("");
  });

  it("for someone who is not the CEO, saving a cap above 0 is disabled with the reason; 0 and Reset still work", async () => {
    start({ cap_usd: 4, overridden: true });
    h.role = "marketing_head";
    wrap();
    const input = screen.getByLabelText("Daily cap (USD)");
    await userEvent.clear(input);
    await userEvent.type(input, "7");
    expect(screen.getByText(/Only the CEO can allow real agent spend\./)).toBeTruthy();
    expect((screen.getByRole("button", { name: "Save cap" }) as HTMLButtonElement).disabled).toBe(true);
    await userEvent.clear(input);
    await userEvent.type(input, "0");
    expect(screen.queryByText(/Only the CEO can allow/)).toBeNull();
    expect((screen.getByRole("button", { name: "Save cap" }) as HTMLButtonElement).disabled).toBe(false); // setting 0 is allowed
    expect((screen.getByRole("button", { name: "Reset to default" }) as HTMLButtonElement).disabled).toBe(false);
  });
});
