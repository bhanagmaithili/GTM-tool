import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { JobView, MeRead, MigrationOverview } from "@/shared/api/generated/model";
import { MigrationSection } from "./MigrationSection";

const api = vi.hoisted(() => ({ data: null as unknown, confirm: vi.fn(), start: vi.fn(), stop: vi.fn(), resume: vi.fn(), undo: vi.fn(), setQueryData: vi.fn(), invalidateQueries: vi.fn(), settings: vi.fn(), preview: vi.fn(), importSheet: vi.fn(), sheetsIn: vi.fn(), retry: vi.fn(), discard: vi.fn(), map: vi.fn(), retryAccount: vi.fn(), accept: vi.fn(), linkedin: vi.fn(), stopAll: vi.fn() }));

vi.mock("@tanstack/react-query", async (load) => ({ ...(await load<object>()), useQueryClient: () => ({ setQueryData: api.setQueryData, invalidateQueries: api.invalidateQueries }) }));
vi.mock("@/features/prospects/AccountSearch", () => ({ AccountSearch: ({ onPick }: { onPick: (account: { id: string }) => void }) => <button onClick={() => onPick({ id: "c1" })}>Acme</button> }));
vi.mock("@/shared/api/generated/migration/migration", () => ({
  useGetMigration: () => ({ data: api.data, isLoading: false, error: null }),
  changeMigrationSettings: api.settings,
  stopAllMigrationJobs: api.stopAll,
  saveMigrationLinkedin: api.linkedin,
  retryMigrationAccount: api.retryAccount,
  acceptMigrationDomain: api.accept,
  previewRepSheet: api.preview,
  importRepSheet: api.importSheet,
  saySheetsAreIn: api.sheetsIn,
  retryUnmatchedRow: api.retry,
  discardUnmatchedRow: api.discard,
  mapUnmatchedRow: api.map,
  getGetMigrationQueryKey: () => ["migration"],
  confirmMigrationSnapshot: api.confirm,
  startMigrationStudioRuns: api.start,
  stopMigrationJob: api.stop,
  resumeMigrationJob: api.resume,
  undoMigrationBatch: api.undo,
}));

const job = (fields: Partial<JobView> = {}): JobView => ({ key: "M3", label: "Contact dedupe", what: "One record per person.", needs: ["M2"], studio: false, status: "not_started", counts: {}, report: {}, credits: {}, stop_reason: null, started_at: null, finished_at: null, can_stop: false, can_resume: false, ...fields });
const overview = (fields: Partial<MigrationOverview> = {}): MigrationOverview => ({
  jobs: [job()], batches: [], done_means: [], heyreach_key_set: false, failed_accounts: [], waiting_domains: [], budgets: { moltsets_records_per_5_hours: 12000, moltsets_records_per_account_stop: 400, moltsets_tokens_floor: 10, exa_per_account: 6, exa_per_account_stop: 8, exa_per_day: 2000, heyreach_actions: 0 }, reps: [{ id: "r1", name: "Sam", role: "sdr", sheets: 0, last_at: null, heyreach_sender_id: null }], unmatched: [], unmatched_total: 0, sheets_in_at: null, first_pass_over: false, snapshot_confirmed_at: null, snapshot_confirmed_by: null, snapshot_note: null, studio_started_at: null, can_start_studio: true, merge_stop_percent: 25, merge_stop_group: 5, merge_stop_cross_domain: true, drafts_per_rep_per_day: 30, ...fields,
}); // prettier-ignore
const page = () => render(<MigrationSection canEdit me={{} as MeRead} />);

describe("Settings: Migration", () => {
  beforeEach(() => {
    for (const mock of [api.confirm, api.start, api.stop, api.resume, api.undo, api.setQueryData, api.settings, api.preview, api.importSheet, api.sheetsIn, api.retry, api.discard, api.map, api.retryAccount, api.accept, api.linkedin, api.stopAll]) mock.mockReset();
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
    expect(screen.getByText("Dry run: would merge: 12")).toBeTruthy();
    expect(screen.getByText("merged: 3")).toBeTruthy();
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

  it("shows a sheet's tabs and columns, then imports only the ticked tabs for the chosen rep", async () => {
    api.data = overview({ snapshot_confirmed_at: "2026-10-31T10:00:00Z" });
    api.preview.mockResolvedValue({ file_name: "s.xlsx", fields: ["email", "title"], tabs: [
      { name: "Yes", rows: 4, columns: [{ header: "Mail", field: "email", example: "a@b.co" }, { header: "Score", field: null, example: "9" }] },
      { name: "No", rows: 2, columns: [{ header: "Mail", field: "email", example: null }] },
    ] }); // prettier-ignore
    api.importSheet.mockResolvedValue({ rows: 4, created: 3, matched: 1, filled: 1, unmatched: 0, notes: 0, conflicts: 0, different_company: 0 });
    page();
    fireEvent.click(screen.getByRole("button", { name: /Import rep sheet/ }));
    const dialog = within(screen.getByRole("dialog"));
    const go = dialog.getByRole("button", { name: "Import" }) as HTMLButtonElement;
    expect(go.disabled).toBe(true);
    const file = new File(["x"], "s.xlsx");
    fireEvent.change(dialog.getByLabelText("Excel or CSV file"), { target: { files: [file] } });
    await waitFor(() => expect(dialog.getByText("Score")).toBeTruthy());
    fireEvent.change(dialog.getByLabelText("Whose sheet"), { target: { value: "r1" } });
    fireEvent.change(dialog.getByLabelText("What Score holds"), { target: { value: "title" } });
    fireEvent.click(dialog.getByRole("checkbox", { name: /No/ }));
    fireEvent.click(go);
    await waitFor(() => expect(api.importSheet).toHaveBeenCalled());
    const sent = api.importSheet.mock.calls[0][0] as { rep_id: string; mappings: string };
    expect(sent.rep_id).toBe("r1");
    expect(JSON.parse(sent.mappings)).toEqual({ Yes: { Mail: "email", Score: "title" } });
    expect(await screen.findByText(/4 rows: 3 new/)).toBeTruthy();
  });

  it("lets someone place, retry or discard a row with no company, and says the sheets are in", async () => {
    const row = { id: "u1", file_name: "s.xlsx", tab: "Yes", row_number: 3, rep_name: "Sam", who: "Ada Lee", company: "Elsewhere", reason: "No company in the CRM matches" };
    api.data = overview({ snapshot_confirmed_at: "2026-10-31T10:00:00Z", unmatched: [row], unmatched_total: 1 });
    for (const mock of [api.map, api.discard, api.retry, api.sheetsIn]) mock.mockResolvedValue(overview());
    page();
    expect(screen.getByText("Ada Lee at Elsewhere")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    await waitFor(() => expect(api.retry).toHaveBeenCalledWith("u1"));
    fireEvent.click(screen.getByRole("button", { name: "Discard" }));
    await waitFor(() => expect(api.discard).toHaveBeenCalledWith("u1"));
    fireEvent.click(screen.getByRole("button", { name: "Choose company" }));
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Acme" }));
    await waitFor(() => expect(api.map).toHaveBeenCalledWith("u1", { company_id: "c1" }));
    fireEvent.click(screen.getByRole("button", { name: "Sheets are in" }));
    await waitFor(() => expect(api.sheetsIn).toHaveBeenCalled());
  });

  it("changes the stop lines and shows what's behind a job's counts", async () => {
    api.settings.mockResolvedValue(overview());
    api.data = overview({ jobs: [job({ report: { by_rep: [{ name: "Sam", skip: 1, fill: 2 }], largest_groups: [{ size: 3, who: "Ada", emails: ["a@b.co"] }], shared_list: ["info@b.co"], left_out_by_reason: { has_a_deal: 4 } } })] });
    page();
    expect(screen.getAllByText("Sam")).toHaveLength(2);
    expect(screen.getByText(/3 records: Ada/)).toBeTruthy();
    expect(screen.getByText(/Shared addresses, not merged: info@b.co/)).toBeTruthy();
    expect(screen.getByText(/Left out: 4 has a deal/)).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Most contacts merged away (%)"), { target: { value: "45" } });
    fireEvent.click(screen.getAllByRole("button", { name: "Save" })[1]);
    await waitFor(() => expect(api.settings).toHaveBeenCalledWith({ merge_stop_percent: 45, merge_stop_group: 5, drafts_per_rep_per_day: 30, merge_stop_cross_domain: true }));
  });

  it("can turn off the stop on merges across domains, and lists those groups", async () => {
    api.data = overview({ jobs: [job({ report: { across_domains_list: [{ size: 2, who: "Ada Lee", domains: ["acme.com", "other.com"] }] } })] });
    api.settings.mockResolvedValue(overview());
    page();
    expect(screen.getByText(/2 records: Ada Lee \(acme.com, other.com\)/)).toBeTruthy();
    fireEvent.click(screen.getByRole("switch", { name: "Stop on a merge across company domains" }));
    fireEvent.click(screen.getAllByRole("button", { name: "Save" })[1]);
    await waitFor(() => expect(api.settings).toHaveBeenCalledWith(expect.objectContaining({ merge_stop_cross_domain: false })));
  });

  it("retries a failed account, accepts a domain, and saves a budget", async () => {
    for (const mock of [api.retryAccount, api.accept, api.settings]) mock.mockResolvedValue(overview());
    api.data = overview({
      jobs: [job({ key: "M7", credits: { moltsets_records: 1200, exa_searches: 40 } }), job({ key: "M8", credits: { exa_searches: 2 } })],
      failed_accounts: [{ company_id: "c1", company: "Lost Co", error: "No result.", tries: 1 }],
      waiting_domains: [{ company_id: "c2", company: "Unsure Co", domain: "unsure.com", reason: "Confidence is medium" }],
    });
    page();
    expect(screen.getByText("1,200")).toBeTruthy();
    expect(screen.getByText("42")).toBeTruthy();
    fireEvent.click(within(screen.getByText("Lost Co").closest("li") as HTMLElement).getByRole("button", { name: "Retry" }));
    await waitFor(() => expect(api.retryAccount).toHaveBeenCalledWith("c1"));
    fireEvent.click(screen.getByRole("button", { name: "Accept" }));
    await waitFor(() => expect(api.accept).toHaveBeenCalledWith("c2"));
    const save = screen.getByRole("button", { name: "Save budgets" }) as HTMLButtonElement;
    expect(save.disabled).toBe(true);
    fireEvent.change(screen.getByLabelText("Exa searches per day"), { target: { value: "3000" } });
    fireEvent.click(save);
    await waitFor(() => expect(api.settings).toHaveBeenCalledWith({ budgets: { exa_per_day: 3000 } }));
  });

  it("saves HeyReach senders, and clears the key field as it never comes back", async () => {
    api.linkedin.mockResolvedValue(overview({ heyreach_key_set: true }));
    page();
    const save = screen.getAllByRole("button", { name: "Save" })[0] as HTMLButtonElement;
    expect(save.disabled).toBe(true);
    const key = screen.getByLabelText("HeyReach API key") as HTMLInputElement;
    expect(key.type).toBe("password");
    fireEvent.change(key, { target: { value: "secret" } });
    fireEvent.change(screen.getByLabelText("Sam's sender ID"), { target: { value: "not a number" } });
    expect(save.disabled).toBe(true);
    fireEvent.change(screen.getByLabelText("Sam's sender ID"), { target: { value: "4242" } });
    fireEvent.click(save);
    await waitFor(() => expect(api.linkedin).toHaveBeenCalledWith({ api_key: "secret", senders: { r1: "4242" } }));
    expect(key.value).toBe("");
  });

  it("reads out each thing done means, true or not", () => {
    api.data = overview({ done_means: [{ key: "jobs", label: "M0 to M10 are done", ok: false, detail: "Not finished: M3." }, { key: "silent", label: "Silent mode is on", ok: true, detail: "On." }] });
    page();
    expect(screen.getByText("1 of 2 are true right now.")).toBeTruthy();
    expect(screen.getByText("Not finished: M3.")).toBeTruthy();
    expect(screen.getByLabelText("True")).toBeTruthy();
    expect(screen.getByLabelText("Not yet")).toBeTruthy();
  });

  it("shows M0's counts against the dump, how long a job took, and asks before stopping everything", async () => {
    api.stopAll.mockResolvedValue(overview());
    api.data = overview({
      snapshot_confirmed_at: "2026-10-31T10:00:00Z",
      jobs: [job({ key: "M0", report: { baseline: { contacts: { expected: 6967, found: 7000, difference: 33 } } } }), job({ key: "M3", started_at: "2026-10-31T10:00:00Z", finished_at: "2026-10-31T10:05:00Z" })],
    });
    page();
    expect(screen.getByText("6967")).toBeTruthy();
    expect(screen.getByText("33")).toBeTruthy();
    expect(screen.getByText(/in 5 minutes/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Stop all jobs" }));
    expect(api.stopAll).not.toHaveBeenCalled();
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Stop all jobs" }));
    await waitFor(() => expect(api.stopAll).toHaveBeenCalled());
  });
});
