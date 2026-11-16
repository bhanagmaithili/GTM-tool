import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { LinkedinFormUploadDialog } from "./LinkedinFormUploadDialog";

const api = vi.hoisted(() => ({ uploadLinkedinFormCsv: vi.fn() }));
vi.mock("@/shared/api/generated/intake/intake", () => ({ uploadLinkedinFormCsv: api.uploadLinkedinFormCsv }));

const checked = { form: "BigBookLGF", rows: 3, added: 2, duplicates: 0, bad: 1, dry_run: true, matched: { email: "Work Email" }, kept_as_answers: ["Q1"], notes: [{ row: 4, reason: "not-an-email isn't an email address." }] };

describe("LinkedinFormUploadDialog", () => {
  it("checks the file first, shows what it found, and adds only after the check", async () => {
    api.uploadLinkedinFormCsv.mockResolvedValueOnce(checked).mockResolvedValueOnce({ ...checked, dry_run: false });
    const onDone = vi.fn();
    render(<LinkedinFormUploadDialog onClose={vi.fn()} onDone={onDone} />);
    const check = screen.getByRole("button", { name: "Check the file" }) as HTMLButtonElement;
    const add = screen.getByRole("button", { name: "Add leads" }) as HTMLButtonElement;
    expect(check.disabled && add.disabled).toBe(true);
    await userEvent.type(screen.getByLabelText("Form name"), "BigBookLGF");
    await userEvent.upload(screen.getByLabelText("The CSV"), new File(["Email\n"], "leads.csv", { type: "text/csv" }));
    await userEvent.click(check);
    expect(await screen.findByText(/2 would be added/)).toBeVisible();
    expect(screen.getByText(/Row 4/)).toBeVisible();
    expect(api.uploadLinkedinFormCsv).toHaveBeenLastCalledWith({ file: expect.any(File) }, { form: "BigBookLGF", dry_run: true });
    await userEvent.click(screen.getByRole("button", { name: "Add 2 leads" }));
    await waitFor(() => expect(onDone).toHaveBeenCalled());
    expect(api.uploadLinkedinFormCsv).toHaveBeenLastCalledWith({ file: expect.any(File) }, { form: "BigBookLGF", dry_run: false });
  });
});
