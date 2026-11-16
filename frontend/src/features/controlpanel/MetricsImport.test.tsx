import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { MetricsImport } from "./MetricsImport";

const state = vi.hoisted(() => ({ calls: [] as { dry_run: boolean }[] }));
vi.mock("@/shared/api/generated/marketing-control-panel/marketing-control-panel", () => ({
  useControlImportMetrics: () => ({
    isPending: false,
    mutate: (v: { data: { dry_run: boolean } }, o: { onSuccess: (r: unknown) => void }) => {
      state.calls.push(v.data);
      o.onSuccess({ dry_run: v.data.dry_run, rows_total: 3, added: 2, duplicates: 0, bad: 1, rows: [{ line: 2, status: "new", metric_key: "a" }, { line: 3, status: "new", metric_key: "b" }, { line: 4, status: "bad", metric_key: "c", reason: "Say where the number came from (the source column)." }] });
    },
  }),
}));
vi.mock("./forms", () => ({ problem: (_e: unknown, d: string) => d, useRefreshPlan: () => () => Promise.resolve() }));

describe("MetricsImport", () => {
  it("checks first, lists the rows that cannot be read, and stores only after Store", async () => {
    render(<MetricsImport onClose={() => {}} />);
    fireEvent.change(screen.getByLabelText("CSV file"), { target: { files: [new File(["x"], "m.csv", { type: "text/csv" })] } });
    fireEvent.click(screen.getByRole("button", { name: "Check file" }));
    expect(await screen.findByText(/Checked: 3 rows. 2 will be stored, 0 already stored, 1 can't be read./)).toBeInTheDocument();
    expect(screen.getByText(/Line 4 \(c\): Can't be read. Say where the number came from/)).toBeInTheDocument();
    expect(state.calls).toEqual([{ file: expect.anything(), dry_run: true }]);
    fireEvent.click(screen.getByRole("button", { name: "Store 2 numbers" }));
    await waitFor(() => expect(state.calls[1].dry_run).toBe(false));
  });
});
