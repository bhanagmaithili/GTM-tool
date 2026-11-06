import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { MigrationPartnerships } from "./MigrationPartnerships";
import type { ImportDryRun } from "./partnershipsImportApi";

const dry: ImportDryRun = {
  ready: false, errors: 1, unmatched: 1, new_tags: { partner_types: ["BrandNew"] },
  tabs: [
    { tab: "Partners", found: true, rows: 2, create: 1, update: 0, skipped: 1, issues: [{ row: 3, kind: "error", message: "Anand is an SDR, and an SDR can't be the owner." }] },
    { tab: "Partner-sourced sales deals", found: true, rows: 1, create: 0, update: 0, skipped: 0, issues: [{ row: 2, kind: "unmatched", message: "No sales deal matches." }] },
  ],
};
vi.mock("./partnershipsImportApi", () => ({ dryRunPartnershipsImport: vi.fn(async () => dry), partnershipsTemplate: vi.fn() }));

describe("MigrationPartnerships", () => {
  it("shows what a dry run found, by row, and says nothing is created", async () => {
    render(<MigrationPartnerships />);
    expect(screen.getByText(/Nothing is created from here yet/)).toBeInTheDocument();
    await userEvent.upload(screen.getByLabelText("Upload a filled template"), new File(["x"], "partners.xlsx"));
    await waitFor(() => expect(screen.getByText("1 to fix")).toBeInTheDocument());
    expect(screen.getByText(/Row 3: Anand is an SDR/)).toBeInTheDocument();
    expect(screen.getByText("1 sales deals not matched")).toBeInTheDocument();
    expect(screen.getByText(/Partner types: BrandNew/)).toBeInTheDocument();
  });
});
