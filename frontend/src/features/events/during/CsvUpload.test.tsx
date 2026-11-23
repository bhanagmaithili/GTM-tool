import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { CsvUpload } from "./CsvUpload";

const http = vi.hoisted(() => ({ fetch: vi.fn(), blob: vi.fn(), save: vi.fn() }));
vi.mock("@/shared/api/http", () => ({ apiFetch: http.fetch, apiBlob: http.blob, isApiError: () => false }));
vi.mock("@/shared/lib/csv", () => ({ downloadBlob: http.save }));
vi.mock("@/shared/ui", async (original) => ({ ...(await original<object>()), toast: { error: vi.fn() } }));

const line = (fields: object) => ({ row: 2, outcome: "new", person: "Ann Lee", company: "Northwind", email: "ann@northwind.example", note: null, account: null, contact: null, ...fields });
const result = (fields: object) => ({
  event: "London Summit", dry_run: true, rows: 5, new: 3, repeat_in_file: 1, already_event_lead: 1, invalid: 0, matches_account: 2, matches_contact: 1, tag: "London Summit", tagged_accounts: 0, tagged_contacts: 0,
  lines: [line({ account: "Northwind" }), line({ row: 3, outcome: "repeat_in_file", note: "The same person is higher up in this file." })], lines_shown_of: 2, ignored_columns: ["Badge ID"], message: "Not used: Badge ID.", ...fields,
});
const show = () => render(<QueryClientProvider client={new QueryClient()}><CsvUpload eventId="e1" eventName="London Summit" /></QueryClientProvider>);
const pick = () => fireEvent.change(screen.getByLabelText("CSV file"), { target: { files: [new File(["email\na@b.test"], "scans.csv", { type: "text/csv" })] } });

describe("Upload a CSV on the booth screen", () => {
  it("checks the file first (nothing saved), then adds on a second click", async () => {
    http.fetch.mockResolvedValueOnce(result({})).mockResolvedValueOnce(result({ dry_run: false, tagged_accounts: 2, tagged_contacts: 1 }));
    show();
    expect(screen.getByRole("button", { name: "Check the file" })).toBeDisabled();
    pick();
    fireEvent.click(screen.getByRole("button", { name: "Check the file" }));
    await screen.findByText("Checked. Nothing is saved yet.");
    expect(http.fetch.mock.calls[0][0]).toBe("/api/v2/events/e1/csv-upload?dry_run=true");
    const text = screen.getByTestId("csv-upload-result").textContent;
    expect(text).toContain("5 rows: 3 new, 1 repeated in the file, 1 already leads, 0 can't be taken.");
    expect(text).toContain('2 rows match an existing account and 1 an existing contact: they get the tag "London Summit".');
    expect(text).toContain("Not used: Badge ID.");
    expect(screen.getByText("Row 3: Repeat in file")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Add 3 leads" }));
    await screen.findByText("Added 3 leads.");
    await waitFor(() => expect(http.fetch.mock.calls[1][0]).toBe("/api/v2/events/e1/csv-upload?dry_run=false"));
    expect(screen.getByTestId("csv-upload-result").textContent).toContain('Tag "London Summit": put on 2 accounts and 1 contact.');
    expect(screen.queryByRole("button", { name: /^Add \d/ })).toBeNull();
  });

  it("offers nothing to add when nothing in the file is new", async () => {
    http.fetch.mockReset().mockResolvedValueOnce(result({ new: 0, lines: [], lines_shown_of: 0 }));
    show();
    pick();
    fireEvent.click(screen.getByRole("button", { name: "Check the file" }));
    await screen.findByText("Checked. Nothing is saved yet.");
    expect(screen.queryByRole("button", { name: /^Add \d/ })).toBeNull();
  });

  it("downloads the sample file", async () => {
    const blob = new Blob(["First name,Last name"]);
    http.blob.mockResolvedValueOnce(blob);
    show();
    fireEvent.click(screen.getByRole("button", { name: "Download the sample file" }));
    await waitFor(() => expect(http.save).toHaveBeenCalledWith("event-leads-template.csv", blob));
    expect(http.blob).toHaveBeenCalledWith("/api/v2/events/during/csv-template");
  });
});
