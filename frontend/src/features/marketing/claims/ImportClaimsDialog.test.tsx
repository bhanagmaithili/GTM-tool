import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { TooltipProvider } from "@/shared/ui";
import { ImportClaimsDialog } from "./ImportClaimsDialog";

const api = vi.hoisted(() => ({ check: vi.fn(), apply: vi.fn() }));
vi.mock("./importApi", () => ({
  useCheckClaimsImport: () => ({ mutate: (file: File, options: { onSuccess: (r: unknown) => void; onError: (e: Error) => void }) => api.check(file).then(options.onSuccess, options.onError), isPending: false }),
  useApplyClaimsImport: () => ({ mutate: (vars: unknown, options: { onSuccess: (r: unknown) => void; onError: (e: Error) => void }) => api.apply(vars).then(options.onSuccess, options.onError), isPending: false }),
}));

const rows = [
  { line: 2, external_id: "C-01", competitor: "Rival Co", claim: "Rival Co charges per seat", action: "create", reason: null, warning: null },
  { line: 3, external_id: "C-02", competitor: "Other Ltd", claim: "Other Ltd has no API", action: "create", reason: null, warning: "The end date has already passed: change it before this can be approved." },
  { line: 4, external_id: "C-03", competitor: "Third Inc", claim: "Third Inc is slow", action: "skip_exists", reason: "Left as it is: a claim with the same ID is already recorded.", warning: null },
  { line: 5, external_id: null, competitor: "", claim: "No competitor here", action: "invalid", reason: "No competitor.", warning: null },
];
const checked = { file_sha: "abc", applied: false, total: 4, create: 2, skip_exists: 1, skip_duplicate: 0, invalid: 1, rows };

function show() {
  return render(
    <TooltipProvider>
      <ImportClaimsDialog onClose={() => undefined} />
    </TooltipProvider>,
  );
}

describe("Import claims from a CSV", () => {
  beforeEach(() => {
    api.check.mockReset().mockResolvedValue(checked);
    api.apply.mockReset().mockResolvedValue({ ...checked, applied: true });
  });

  it("checks the file first and lists what would be added, left alone or refused, adding nothing yet", async () => {
    show();
    await userEvent.upload(screen.getByLabelText("Claims CSV file"), new File(["x"], "claims.csv", { type: "text/csv" }));
    expect(await screen.findByText(/Nothing is saved until you press Add/)).toBeInTheDocument();
    expect(screen.getByText("Already there")).toBeInTheDocument();
    expect(screen.getByText("Can't use")).toBeInTheDocument();
    expect(screen.getByText("No competitor.")).toBeInTheDocument();
    expect(screen.getByText(/end date has already passed/)).toBeInTheDocument();
    expect(api.apply).not.toHaveBeenCalled();
  });

  it("adds only after the check, sending the checked file's fingerprint", async () => {
    show();
    await userEvent.upload(screen.getByLabelText("Claims CSV file"), new File(["x"], "claims.csv", { type: "text/csv" }));
    await userEvent.click(await screen.findByRole("button", { name: "Add 2 claims" }));
    await waitFor(() => expect(api.apply).toHaveBeenCalledTimes(1));
    expect(api.apply.mock.calls[0]?.[0]).toMatchObject({ sha: "abc" });
    expect(await screen.findByText(/2 added/)).toBeInTheDocument();
  });

  it("shows the server's reason when a file can't be checked and offers no Add button", async () => {
    api.check.mockRejectedValue(new Error("The file needs these columns"));
    show();
    await userEvent.upload(screen.getByLabelText("Claims CSV file"), new File(["x"], "bad.csv", { type: "text/csv" }));
    expect(await screen.findByText("The file needs these columns")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /^Add / })).toBeNull();
  });
});
