import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { JobView, MeRead, MigrationOverview } from "@/shared/api/generated/model";
import { MigrationSection } from "./MigrationSection";

const api = vi.hoisted(() => ({ data: null as unknown, confirm: vi.fn(), start: vi.fn(), stop: vi.fn(), resume: vi.fn(), undo: vi.fn(), setQueryData: vi.fn() }));

vi.mock("@tanstack/react-query", async (load) => ({ ...(await load<object>()), useQueryClient: () => ({ setQueryData: api.setQueryData }) }));
vi.mock("@/shared/api/generated/migration/migration", () => ({
  useGetMigration: () => ({ data: api.data, isLoading: false, error: null }),
  getGetMigrationQueryKey: () => ["migration"],
  confirmMigrationSnapshot: api.confirm,
  startMigrationStudioRuns: api.start,
  stopMigrationJob: api.stop,
  resumeMigrationJob: api.resume,
  undoMigrationBatch: api.undo,
}));

const job = (fields: Partial<JobView> = {}): JobView => ({ key: "M3", label: "Contact dedupe", what: "One record per person.", needs: ["M2"], studio: false, status: "not_started", counts: {}, report: {}, credits: {}, stop_reason: null, started_at: null, finished_at: null, can_stop: false, can_resume: false, ...fields });
const overview = (fields: Partial<MigrationOverview> = {}): MigrationOverview => ({
  jobs: [job()], batches: [], snapshot_confirmed_at: null, snapshot_confirmed_by: null, snapshot_note: null, studio_started_at: null, can_start_studio: true, merge_stop_percent: 30, merge_stop_group: 25, drafts_per_rep_per_day: 30, ...fields,
}); // prettier-ignore
const page = () => render(<MigrationSection canEdit me={{} as MeRead} />);

describe("Settings: Migration", () => {
  beforeEach(() => {
    for (const mock of [api.confirm, api.start, api.stop, api.resume, api.undo, api.setQueryData]) mock.mockReset();
    api.data = overview();
  });

  it("won't confirm a snapshot without saying where it is, or start Studio before one", async () => {
    api.confirm.mockResolvedValue(overview({ snapshot_confirmed_at: "2026-10-31T10:00:00Z" }));
    page();
    expect((screen.getByRole("button", { name: "Start Studio runs" }) as HTMLButtonElement).disabled).toBe(true);
    const confirm = screen.getByRole("button", { name: "Confirm snapshot" }) as HTMLButtonElement;
    expect(confirm.disabled).toBe(true);
    fireEvent.change(screen.getByLabelText("Where the snapshot is"), { target: { value: "Azure backup" } });
    fireEvent.click(confirm);
    await waitFor(() => expect(api.confirm).toHaveBeenCalledWith({ note: "Azure backup" }));
  });

  it("shows what each job found and did, and why it stopped", () => {
    api.data = overview({ jobs: [job({ status: "stopped", report: { would_merge: 12 }, counts: { merged: 3 }, stop_reason: "Stopped by Ada.", can_resume: true })] });
    page();
    expect(screen.getByText("Dry run: 12 would merge")).toBeTruthy();
    expect(screen.getByText("3 merged")).toBeTruthy();
    expect(screen.getByText("Stopped by Ada.")).toBeTruthy();
    expect(screen.getByRole("button", { name: /Resume/ })).toBeTruthy();
  });

  it("asks before starting Studio runs, and only offers it to who can", async () => {
    api.data = overview({ snapshot_confirmed_at: "2026-10-31T10:00:00Z" });
    api.start.mockResolvedValue(overview({ studio_started_at: "2026-10-31T10:00:00Z", can_start_studio: false }));
    page();
    fireEvent.click(screen.getByRole("button", { name: "Start Studio runs" }));
    expect(api.start).not.toHaveBeenCalled();
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Start" }));
    await waitFor(() => expect(api.start).toHaveBeenCalled());
  });

  it("asks before undoing a batch", async () => {
    api.undo.mockResolvedValue(overview());
    api.data = overview({ batches: [{ id: "b1", job_key: "M3", label: "Dedupe, first pass", status: "open", counts: {}, changes: 40, by: null, created_at: "2026-10-31T10:00:00Z", undone_at: null }] });
    page();
    fireEvent.click(screen.getByRole("button", { name: /Undo batch/ }));
    expect(api.undo).not.toHaveBeenCalled();
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Undo batch" }));
    await waitFor(() => expect(api.undo).toHaveBeenCalledWith("b1"));
  });
});
