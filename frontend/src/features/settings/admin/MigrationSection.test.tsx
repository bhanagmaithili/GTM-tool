import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { StartButton, JobView, MeRead, MigrationOverview, ProspectingEstimate } from "@/shared/api/generated/model";
import { MigrationSection } from "./MigrationSection";

const api = vi.hoisted(() => ({ estimate: vi.fn(), release: vi.fn(), readFolder: vi.fn(), importFolder: vi.fn(), data: null as unknown, confirm: vi.fn(), start: vi.fn(), stop: vi.fn(), resume: vi.fn(), undo: vi.fn(), setQueryData: vi.fn(), invalidateQueries: vi.fn(), settings: vi.fn(), preview: vi.fn(), importSheet: vi.fn(), sheetsIn: vi.fn(), retry: vi.fn(), discard: vi.fn(), map: vi.fn(), retryAccount: vi.fn(), accept: vi.fn(), linkedin: vi.fn(), stopAll: vi.fn() }));

vi.mock("@tanstack/react-query", async (load) => ({ ...(await load<object>()), useQueryClient: () => ({ setQueryData: api.setQueryData, invalidateQueries: api.invalidateQueries }) }));
vi.mock("@/features/prospects/AccountSearch", () => ({ AccountSearch: ({ onPick }: { onPick: (account: { id: string }) => void }) => <button onClick={() => onPick({ id: "c1" })}>Acme</button> }));
vi.mock("@/shared/api/generated/migration/migration", () => ({
  useGetMigration: () => ({ data: api.data, isLoading: false, error: null }),
  useGetMigrationEstimate: (params: { hold: string[] }) => ({ data: api.estimate(params) }),
  releaseHeldAccounts: api.release,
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
  startMigrationRun: api.start,
  readExistingDataFolder: api.readFolder,
  importExistingDataFolder: api.importFolder,
  stopMigrationJob: api.stop,
  resumeMigrationJob: api.resume,
  undoMigrationBatch: api.undo,
}));

const job = (fields: Partial<JobView> = {}): JobView => ({ key: "M3", label: "Contact dedupe", what: "One record per person.", needs: ["M2"], studio: false, status: "not_started", counts: {}, report: {}, credits: {}, stop_reason: null, started_at: null, finished_at: null, can_stop: false, can_resume: false, ...fields });
const emptyEstimate = (fields: Partial<ProspectingEstimate> = {}): ProspectingEstimate => ({ part_1: { accounts: 0 }, held: { accounts: 0 }, older_review: { accounts: 0 }, left_out: {}, moltsets_tokens_left: null, tokens_warning: null, export_31_oct: {}, ...fields });
const overview = (fields: Partial<MigrationOverview> = {}): MigrationOverview => ({
  jobs: [job()], batches: [], done_means: [], heyreach_key_set: false, failed_accounts: [], waiting_domains: [], budgets: { moltsets_records_per_5_hours: 12000, moltsets_records_per_account_stop: 400, moltsets_tokens_floor: 10, exa_per_account: 6, exa_per_account_stop: 8, exa_per_day: 2000, heyreach_actions: 0 }, reps: [{ id: "r1", name: "Sam", role: "sdr", sheets: 0, last_at: null, heyreach_sender_id: null }], unmatched: [], unmatched_total: 0, sheets_in_at: null, first_pass_over: false, snapshot_confirmed_at: null, snapshot_confirmed_by: null, snapshot_note: null, merge_stop_percent: 25, merge_stop_group: 5, merge_stop_cross_domain: true, starts: [start("intent", "Start intent (M6)", "M6"), start("resourcing", "Start re-sourcing (M8)", "M8"), start("prospecting", "Start prospecting (M7)", "M7")], last_tick_at: new Date().toISOString(), estimate: emptyEstimate(), hold_choices: [], held_users: [], release_held: null, held_accounts: [], existing_folder_link: null, existing_fields: [], drafts_per_rep_per_day: 30, ...fields,
}); // prettier-ignore
const page = () => render(<MigrationSection canEdit me={{} as MeRead} />);
const start = (key: string, label: string, jobKey: string, fields: Partial<StartButton> = {}): StartButton => ({ key, label, job: jobKey, started_at: null, can_click: false, why_not: "Confirm the snapshot first.", ...fields });

describe("Settings: Migration", () => {
  beforeEach(() => {
    for (const mock of [api.confirm, api.start, api.stop, api.resume, api.undo, api.setQueryData, api.settings, api.preview, api.importSheet, api.sheetsIn, api.retry, api.discard, api.map, api.retryAccount, api.accept, api.linkedin, api.stopAll]) mock.mockReset();
    api.data = overview();
  });

  it("won't confirm a snapshot without saying where it is, or start Studio before one", async () => {
    api.confirm.mockResolvedValue(overview({ snapshot_confirmed_at: "2026-10-31T10:00:00Z" }));
    page();
    expect((screen.getByRole("button", { name: "Start intent (M6)" }) as HTMLButtonElement).disabled).toBe(true);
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

  it("asks before each start button, and only that one goes", async () => {
    api.data = overview({ snapshot_confirmed_at: "2026-10-31T10:00:00Z", starts: [start("intent", "Start intent (M6)", "M6", { can_click: true, why_not: null }), start("prospecting", "Start prospecting (M7)", "M7")] });
    api.start.mockResolvedValue(overview());
    page();
    fireEvent.click(screen.getByRole("button", { name: "Start intent (M6)" }));
    expect(api.start).not.toHaveBeenCalled();
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Start" }));
    await waitFor(() => expect(api.start).toHaveBeenCalledWith("intent", null));
  });

  it("keeps prospecting locked and says why, and shows the estimate", () => {
    api.data = overview({
      snapshot_confirmed_at: "2026-10-31T10:00:00Z",
      starts: [start("prospecting", "Start prospecting (M7)", "M7", { why_not: "Waiting for existing data: import the folder first (M2b), so no credits go on what Beacon already has." })],
      estimate: emptyEstimate({
        part_1: {
          accounts: 300, new: 200, fill: 60, enrich: 30, skip: 10, contacts_with_gaps: 500, directors_missing_phone: 120, moltsets_records: 80120, moltsets_phone_tokens: 1200, exa_searches: 1200, fullenrich_credits: 900, hours_at_records_budget: 33.4, days_at_exa_budget: 0.6,
          by_rep: [{ name: "Sam", skip: 1, fill: 2, enrich: 4, new: 3, moltsets_records: 1204, moltsets_phone_tokens: 24, exa_searches: 18, fullenrich_credits: 12 }],
          largest: [{ company_id: "c1", company: "Acme", owner: "Sam", mode: "new", moltsets_records: 400, moltsets_phone_tokens: 8, exa_searches: 6, fullenrich_credits: 88 }],
        },
        held: { accounts: 20, new: 5, fill: 5, enrich: 5, skip: 5 },
        left_out: { skip_late_stage: 26, skip_past: 800, agency: 3 },
        moltsets_tokens_left: 900,
        tokens_warning: "These could use up to 1,200 phone tokens, and 900 are left. The run still stops at the 10-token guard.",
        export_31_oct: { part_1: { accounts: 434, new: 137 }, held: { accounts: 133 }, left_out: { skip_late_stage: 26, skip_past: 791 } },
      }),
    }); // prettier-ignore
    page();
    expect((screen.getByRole("button", { name: "Start prospecting (M7)" }) as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getByText(/Waiting for existing data/)).toBeTruthy();
    const numbers = within(screen.getByRole("table", { name: "Part 1, the held accounts and the older accounts, side by side" }));
    expect(within(numbers.getByRole("row", { name: /^Accounts/ })).getAllByRole("cell").map((cell) => cell.textContent)).toEqual(["300export 434", "20export 133", "0"]);
    expect(numbers.getByRole("rowheader", { name: /^Enrich:/ })).toBeTruthy();
    expect(numbers.getByRole("rowheader", { name: "FullEnrich credits, at most" })).toBeTruthy();
    expect(screen.getByText(/Part 1: about 33.4 hours at the 5-hour MoltSets budget/)).toBeTruthy();
    expect(screen.getByRole("alert").textContent).toContain("900 are left");
    expect(screen.getByText("900 MoltSets phone tokens left, as Studio last reported.")).toBeTruthy();
    expect(screen.getByText(/POC or later, never prospected: 26 \(export 26\)/)).toBeTruthy();
    expect(screen.getByText(/Agency: 3/)).toBeTruthy();
    expect(screen.getByText(/Acme \(Sam, new\): 400 records, 8 tokens, 6 Exa/)).toBeTruthy();
  });

  it("says when no worker has run the jobs for a while, and only then", () => {
    const ago = (minutes: number) => new Date(Date.now() - minutes * 60_000).toISOString();
    api.data = overview({ snapshot_confirmed_at: ago(600), last_tick_at: ago(2) });
    const { unmount } = page();
    expect(screen.queryByText(/No worker has run these jobs/)).toBeNull();
    unmount();
    api.data = overview({ snapshot_confirmed_at: ago(600), last_tick_at: ago(30) });
    page();
    expect(screen.getByRole("alert").textContent).toMatch(/No worker has run these jobs since .*carries on from where it stopped/);
  });

  it("says when a file's already in, and when there's nothing new", () => {
    api.data = overview({ snapshot_confirmed_at: "2026-10-31T10:00:00Z", jobs: [job({ key: "M2b", status: "dry_run_done", report: { files: [{ id: "f1", name: "Old.xlsx", rep_id: null, error: null, tabs: [], already_imported: true }, { id: "f2", name: "New.xlsx", rep_id: null, error: null, tabs: [{ name: "A", rows: 1, role: "import", columns: [] }] }], file_count: 1, tab_count: 1, row_count: 1 } })] });
    const { unmount } = page();
    expect(screen.getByText("Already imported, so it's skipped.")).toBeTruthy();
    unmount();
    api.data = overview({ snapshot_confirmed_at: "2026-10-31T10:00:00Z", jobs: [job({ key: "M2b", status: "done", report: { nothing_new: true } })] });
    page();
    expect(screen.getByText(/Nothing new in that folder/)).toBeTruthy();
  });

  it("reads a folder, shows what's in it, and imports what's still ticked", async () => {
    api.readFolder.mockResolvedValue(overview());
    api.importFolder.mockResolvedValue(overview());
    const files = [
      { id: "f1", name: "Deals.xlsx", rep_id: null, error: null, tabs: [{ name: "Active", rows: 12, role: "import", columns: [{ header: "Stage", field: "deal_stage", example: "Demo Done" }] }, { name: "Old", rows: 3, role: "import", columns: [{ header: "Name", field: "full_name", example: "Ada" }] }, { name: "Read me", rows: 1, role: "import", read_me: true, notes: ["Phones: d+ means a direct line"], columns: [] }] },
      { id: "f2", name: "Sam leads.csv", rep_id: "r1", error: null, tabs: [{ name: "Need Prospecting", rows: 4, role: "fill", columns: [{ header: "Email", field: "email", example: "a@b.co" }] }] },
      { id: "f3", name: "Notes.pdf", rep_id: null, error: "Not a sheet, so it's left out.", tabs: [] },
    ]; // prettier-ignore
    api.data = overview({ snapshot_confirmed_at: "2026-10-31T10:00:00Z", existing_fields: ["email", "deal_stage", "full_name"], jobs: [job({ key: "M2b", label: "Existing data", status: "dry_run_done", report: { files, file_count: 2, tab_count: 3, row_count: 19 } })] });
    page();
    fireEvent.change(screen.getByLabelText("Google Drive folder"), { target: { value: "https://drive.google.com/drive/folders/abc" } });
    fireEvent.click(screen.getByRole("button", { name: "Read folder" }));
    await waitFor(() => expect(api.readFolder).toHaveBeenCalledWith({ link: "https://drive.google.com/drive/folders/abc" }));
    expect(screen.getByText(/2 files, 3 tabs, 19 rows/)).toBeTruthy();
    expect(screen.getByText("Not a sheet, so it's left out.")).toBeTruthy();
    expect(screen.getByText("Phones: d+ means a direct line")).toBeTruthy();
    expect((screen.getByRole("checkbox", { name: /Read me/ }) as HTMLInputElement).checked).toBe(false);
    expect((screen.getByLabelText("What to do with Need Prospecting") as HTMLSelectElement).value).toBe("fill");
    fireEvent.click(screen.getByRole("checkbox", { name: /Old/ }));
    fireEvent.click(screen.getByRole("button", { name: "Import what's ticked" }));
    await waitFor(() => expect(api.importFolder).toHaveBeenCalledWith({ files: { f1: { rep_id: null, tabs: { Active: { Stage: "deal_stage" } }, roles: { Active: "import", Old: "import" } }, f2: { rep_id: "r1", tabs: { "Need Prospecting": { Email: "email" } }, roles: { "Need Prospecting": "fill" } } } }));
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
