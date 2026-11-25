import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ImportAccountsDialog } from "./ImportAccountsDialog";
import type { SourcingImportPreview } from "./importApi";

const api = vi.hoisted(() => ({ preview: vi.fn(), commit: vi.fn(), done: vi.fn(), close: vi.fn() }));
vi.mock("./importApi", () => ({ previewAccountImport: api.preview, importSourcingAccounts: api.commit }));

const preview = (fields: Partial<SourcingImportPreview> = {}): SourcingImportPreview => ({
  rows: 3, will_import: 1, new: 1, near_duplicates: 0, returning: 0, existing: 1, already_queued: 0, invalid: 1, free_mail: 0, duplicates_in_list: 0, empty: 0, queue: "Annie's Account Research queue",
  lines: [
    { row: 1, company: "Newco", domain: "newco.com", outcome: "new" },
    { row: 2, company: "Acme", domain: "acme.com", outcome: "existing", note: "Company already in the CRM: Acme Corp." },
    { row: 3, company: "Bad", domain: "", outcome: "invalid_domain", note: "No domain: the import needs one per company." },
  ],
  ...fields,
});

const open = (section: "sales" | "partner" = "sales") => render(<ImportAccountsDialog section={section} open onClose={api.close} onImported={api.done} />);

describe("Import accounts", () => {
  beforeEach(() => {
    for (const mock of Object.values(api)) mock.mockReset();
    api.preview.mockResolvedValue(preview());
    api.commit.mockResolvedValue({ imported: 1, skipped: 2, queue: "Annie's Account Research queue" });
  });

  it("previews with the section it was opened from and shows each row's result", async () => {
    open("partner");
    fireEvent.change(screen.getByPlaceholderText(/Company,Domain/), { target: { value: "Company,Domain\nNewco,newco.com" } });
    fireEvent.click(screen.getByRole("button", { name: "Preview" }));
    await waitFor(() => expect(api.preview).toHaveBeenCalledWith({ section: "partner", text: "Company,Domain\nNewco,newco.com", filename: undefined }));
    expect(await screen.findByText("Existing account")).toBeTruthy();
    expect(screen.getByText("Invalid domain")).toBeTruthy();
    expect(screen.getByText("Company already in the CRM: Acme Corp.")).toBeTruthy();
  });

  it("imports what the preview counted, with that count so a changed list stops", async () => {
    open();
    fireEvent.change(screen.getByPlaceholderText(/Company,Domain/), { target: { value: "x" } });
    fireEvent.click(screen.getByRole("button", { name: "Preview" }));
    fireEvent.click(await screen.findByRole("button", { name: "Import 1" }));
    await waitFor(() => expect(api.commit).toHaveBeenCalledWith({ section: "sales", text: "x", filename: undefined, expected: 1 }));
    await waitFor(() => expect(api.done).toHaveBeenCalled());
  });

  it("offers no import when nothing would be added", async () => {
    api.preview.mockResolvedValue(preview({ will_import: 0, new: 0 }));
    open();
    fireEvent.change(screen.getByPlaceholderText(/Company,Domain/), { target: { value: "x" } });
    fireEvent.click(screen.getByRole("button", { name: "Preview" }));
    const button = (await screen.findByRole("button", { name: "Import 0" })) as HTMLButtonElement;
    expect(button.disabled).toBe(true);
  });

  it("shows the first rows of a long list and says the import covers all of them", async () => {
    const lines = Array.from({ length: 450 }, (_, i) => ({ row: i + 1, company: `Co ${i}`, domain: `co${i}.com`, outcome: "new" as const }));
    api.preview.mockResolvedValue(preview({ rows: 450, will_import: 450, new: 450, existing: 0, invalid: 0, lines }));
    open();
    fireEvent.change(screen.getByPlaceholderText(/Company,Domain/), { target: { value: "x" } });
    fireEvent.click(screen.getByRole("button", { name: "Preview" }));
    expect(await screen.findByText(/Showing the first 200 of 450 rows/)).toBeTruthy();
  });

  it("tells people the AE and SDR columns exist, and shows who each row will go to and why one was left out", async () => {
    api.preview.mockResolvedValue(
      preview({
        will_import: 2,
        with_owners: 1,
        lines: [
          { row: 1, company: "Newco", domain: "newco.com", outcome: "new", ae: "Ada AE", sdr: "Sam SDR" },
          { row: 2, company: "Oldco", domain: "oldco.com", outcome: "new", ae: "", sdr: "", note: "Imported without AE (AE: nobody@beacon.li isn't a user here)." },
        ],
      }),
    );
    open();
    expect(screen.getByText(/optionally AE and SDR/)).toBeTruthy();
    fireEvent.change(screen.getByPlaceholderText(/Company,Domain,AE,SDR/), { target: { value: "Company,Domain,AE,SDR\nNewco,newco.com,ada@beacon.li,sam@beacon.li" } });
    fireEvent.click(screen.getByRole("button", { name: "Preview" }));
    expect(await screen.findByText("AE Ada AE · SDR Sam SDR")).toBeTruthy();
    expect(screen.getByText(/1 with an AE or SDR from the file/)).toBeTruthy();
    expect(screen.getByText(/Imported without AE \(AE: nobody@beacon.li isn't a user here\)/)).toBeTruthy();
  });
});
