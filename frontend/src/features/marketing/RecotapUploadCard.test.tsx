import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { RecotapUploadCard } from "./RecotapUploadCard";

const state = vi.hoisted(() => ({ calls: [] as { params: { dry_run: boolean; kind: string } }[], disabled: false, on: false }));
vi.mock("@/shared/api/http", () => ({ apiFetch: async () => ({ enabled: state.on }) }));
vi.mock("@/shared/api/generated/intent/intent", () => ({
  getListMarketingSignalsQueryKey: () => ["signals"],
  useUploadRecotapAccounts: () => ({
    isPending: false,
    mutateAsync: async (v: { params: { dry_run: boolean; kind: string } }) => {
      state.calls.push(v);
      return { rows: 5, stored: 3, on_account: 2, unmatched: 1, duplicates: 0, bad: 2, disabled: state.disabled, dry_run: v.params.dry_run, notes: [{ row: 5, reason: "No usable domain on this row." }] };
    },
  }),
}));

const show = () =>
  render(
    <QueryClientProvider client={new QueryClient()}>
      <RecotapUploadCard />
    </QueryClientProvider>,
  );
const pick = () => fireEvent.change(screen.getByLabelText("Recotap file"), { target: { files: [new File(["x"], "r.csv", { type: "text/csv" })] } });

describe("RecotapUploadCard", () => {
  it("checks first, says what would be kept, and adds only after the check", async () => {
    state.calls = [];
    state.disabled = false;
    show();
    pick();
    fireEvent.change(screen.getByLabelText("Rows without a type are"), { target: { value: "high_intent_page_visit" } });
    fireEvent.click(screen.getByRole("button", { name: /Check the file/ }));
    expect(await screen.findByText(/Check: 5 rows. 3 would be kept \(2 on an account, 1 waiting in triage\)/)).toBeInTheDocument();
    expect(screen.getByText("Row 5: No usable domain on this row.")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Add 3 signals" }));
    await waitFor(() => expect(state.calls).toHaveLength(2));
    expect(state.calls.map((c) => [c.params.dry_run, c.params.kind])).toEqual([[true, "high_intent_page_visit"], [false, "high_intent_page_visit"]]);
  });

  it("says nothing was kept while the switch is off", async () => {
    state.calls = [];
    state.disabled = true;
    show();
    pick();
    fireEvent.click(screen.getByRole("button", { name: /Check the file/ }));
    expect(await screen.findByText(/switched off, so nothing was kept/)).toBeInTheDocument();
  });

  it("says whether marketing signals are on or off, and that nothing is kept while off", async () => {
    state.on = false;
    const view = show();
    expect(await screen.findByText(/Marketing signals: Off\..*nothing is kept while the switch is off/)).toBeInTheDocument();
    view.unmount();
    state.on = true;
    show();
    expect(await screen.findByText(/Marketing signals: On\./)).toBeInTheDocument();
  });
});
