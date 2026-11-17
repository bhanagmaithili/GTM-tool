import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { ScanImport } from "./ScanImport";

const http = vi.hoisted(() => ({ fetch: vi.fn() }));
vi.mock("@/shared/api/http", () => ({ apiFetch: http.fetch, isApiError: () => false }));
vi.mock("@/shared/ui", async (original) => ({ ...(await original<object>()), toast: { error: vi.fn() } }));

const result = (fields: object) => ({ event: "London Summit", dry_run: true, rows: 5, new: 3, already_here: 1, in_file_twice: 0, bad: 1, matched: 2, not_in_crm: 1, not_in_crm_rows: [{ row: 4, person: "Ada Lee", company: "Newco", email: "ada@newco.test" }], notes: [{ row: 6, reason: "No name and no email." }], kept_out: [], ...fields });
const show = () => render(<QueryClientProvider client={new QueryClient()}><ScanImport eventId="e1" onClose={vi.fn()} /></QueryClientProvider>);
const pick = () => fireEvent.change(screen.getByLabelText("Scan file"), { target: { files: [new File(["name,email\nAda,a@b.test"], "scans.csv", { type: "text/csv" })] } });

describe("Import scan file", () => {
  it("checks the file first (nothing saved), then imports on a second click", async () => {
    http.fetch.mockResolvedValueOnce(result({})).mockResolvedValueOnce(result({ dry_run: false }));
    show();
    expect(screen.getByRole("button", { name: "Check the file" })).toBeDisabled();
    pick();
    fireEvent.click(screen.getByRole("button", { name: "Check the file" }));
    await screen.findByText("Checked. Nothing is saved yet.");
    expect(http.fetch.mock.calls[0][0]).toBe("/api/v2/events/e1/scan-import?dry_run=true");
    expect(screen.getByTestId("scan-import-result").textContent).toContain("5 rows: 3 new, 1 already here, 0 twice in the file, 1 skipped. Of the new ones, 2 match an account and 1 are not in the CRM.");
    expect(screen.getByText("Ada Lee · Newco · ada@newco.test")).toBeInTheDocument();
    expect(screen.getByText("Row 6: No name and no email.")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Import 3 leads" }));
    await screen.findByText("Imported 3 leads.");
    await waitFor(() => expect(http.fetch.mock.calls[1][0]).toBe("/api/v2/events/e1/scan-import?dry_run=false"));
  });

  it("offers no import when nothing in the file is new", async () => {
    http.fetch.mockReset().mockResolvedValueOnce(result({ new: 0, matched: 0, not_in_crm: 0, not_in_crm_rows: [], notes: [] }));
    show();
    pick();
    fireEvent.click(screen.getByRole("button", { name: "Check the file" }));
    await screen.findByText("Checked. Nothing is saved yet.");
    expect(screen.queryByRole("button", { name: /^Import \d/ })).toBeNull();
  });
});
