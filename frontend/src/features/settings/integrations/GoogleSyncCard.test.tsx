import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { GoogleSyncCard, LastSynced } from "./GoogleSyncCard";

const state = vi.hoisted(() => ({
  status: { enabled: false, gsc_site: "sc-domain:beacon.li", ga4_property: "485816560", has_key: false, service_account_email: null, can_save_key: true, last_synced_at: null, last_week_start: null, last_status: null, last_error: null, recent: [] } as Record<string, unknown>,
  calls: [] as string[],
}));
vi.mock("@/shared/api/generated/marketing-control-panel/marketing-control-panel", () => ({
  getGoogleSyncStatusQueryKey: () => ["google-sync"],
  useGoogleSyncStatus: () => ({ data: state.status, isPending: false, isError: false }),
  useGoogleSyncSaveKey: () => ({ isPending: false, mutate: (v: { data: { key: string } }, o: { onSuccess: () => void }) => { state.calls.push(`key:${v.data.key}`); o.onSuccess(); } }),
  useGoogleSyncSwitch: () => ({ isPending: false, mutate: (v: { data: { enabled: boolean } }, o: { onSuccess: () => void }) => { state.calls.push(`switch:${v.data.enabled}`); o.onSuccess(); } }),
  useGoogleSyncTest: () => ({ isPending: false, mutate: (_v: unknown, o: { onSuccess: (r: unknown) => void }) => o.onSuccess({ search_console: "ok", ga4: "Google refused the report: add the service account's email as a user of that property." }) }),
  useGoogleSyncSettings: () => ({ isPending: false, mutate: (v: { data: { calculator_event: string } }, o: { onSuccess: () => void }) => { state.calls.push(`event:${v.data.calculator_event}`); o.onSuccess(); } }),
  useGoogleSyncBackfill: () => ({
    isPending: false,
    mutate: (v: { data: { dry_run: boolean } }, o: { onSuccess: (r: unknown) => void }) => {
      state.calls.push(`backfill:${v.data.dry_run}`);
      o.onSuccess(v.data.dry_run ? { dry_run: true, missing: 5, remaining: 5, previews: [{ page_rows_written: 10, site_rows_written: 7 }, { page_rows_written: 10, site_rows_written: 7 }, { page_rows_written: 10, site_rows_written: 7 }], done: [], failed: null } : { dry_run: false, missing: 5, remaining: 2, previews: [], done: ["2026-10-19", "2026-10-26", "2026-11-02"], failed: null });
    },
  }),
  useGoogleSyncReread: () => ({
    isPending: false,
    mutate: (_v: unknown, o: { onSuccess: (r: unknown) => void }) => {
      state.calls.push("reread");
      o.onSuccess({ weeks: ["2026-11-02", "2026-11-09"], site_rows_written: 40, site_rows_skipped_manual: 2, page_rows_written: 10, page_rows_skipped_manual: 0, failed: null });
    },
  }),
  useGoogleSyncDryRun: () => ({
    isPending: false,
    mutate: (_v: unknown, o: { onSuccess: (r: unknown) => void }) =>
      o.onSuccess({ week_start: "2026-11-09", week_end: "2026-11-15", dry_run: true, pages_read: 10, pages_matched: 4, page_rows_written: 30, page_rows_skipped_manual: 1, site_rows_written: 7, site_rows_skipped_manual: 0, unmatched: [{ page: "beacon.li/no-asset", clicks: 5, sessions: 0 }], site: {} }),
  }),
}));

const show = () => render(<QueryClientProvider client={new QueryClient()}><GoogleSyncCard /></QueryClientProvider>);

describe("GoogleSyncCard", () => {
  it("starts Off with the switch locked until a key is saved, and saves the key write-only", () => {
    state.calls = [];
    show();
    expect(screen.getByText("Google sync is Off")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Turn on" })).toBeDisabled();
    expect(screen.getByText("No key saved.")).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText(/Key file/), { target: { value: '{"type":"service_account"}' } });
    fireEvent.click(screen.getByRole("button", { name: "Save key" }));
    expect(state.calls).toEqual(['key:{"type":"service_account"}']);
    expect((screen.getByLabelText(/Key file/) as HTMLTextAreaElement).value).toBe("");
  });

  it("asks first, then re-reads the last 2 finished weeks and says what was written and left alone", () => {
    state.calls = [];
    state.status = { ...state.status, has_key: true };
    show();
    const ask = vi.spyOn(window, "confirm").mockReturnValueOnce(false).mockReturnValueOnce(true);
    fireEvent.click(screen.getByRole("button", { name: "Re-read the last 2 finished weeks now" }));
    expect(state.calls).toEqual([]);
    fireEvent.click(screen.getByRole("button", { name: "Re-read the last 2 finished weeks now" }));
    expect(state.calls).toEqual(["reread"]);
    expect(screen.getByText(/Read 2 weeks .*Wrote 40 numbers; 2 left alone because someone entered them\./)).toBeInTheDocument();
    ask.mockRestore();
  });

  it("while a re-read runs it says so and locks the button; afterwards it shows the last run's result from the run row", () => {
    const before = state.status;
    state.status = { ...state.status, has_key: true, recent: [{ week_start: "2026-11-09", kind: "manual", status: "running", error: null, finished_at: "2026-11-19T02:00:00Z", counts: {} }] };
    const view = show();
    expect(screen.getByText(/A re-read is running\./)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Re-read the last 2 finished weeks now" })).toBeDisabled();
    view.unmount();
    state.status = { ...state.status, recent: [{ week_start: "2026-11-09", kind: "manual", status: "ok", error: null, finished_at: "2026-11-19T02:01:00Z", counts: { site_rows_written: 38, site_rows_skipped_manual: 1 } }, { week_start: "2026-11-02", kind: "manual", status: "failed", error: "Google refused the report.", finished_at: "2026-11-19T02:00:00Z", counts: {} }] };
    show();
    expect(screen.getByText(/Last re-read, week of .*: 38 numbers written, 1 left alone because someone entered them/)).toBeInTheDocument();
    expect(screen.getByText(/failed: Google refused the report\./)).toBeInTheDocument();
    state.status = before;
  });

  it("tests the connection, shows a dry run that keeps nothing, and turns on once a key is saved", () => {
    state.calls = [];
    state.status = { ...state.status, has_key: true, service_account_email: "sync@x.iam.gserviceaccount.com" };
    show();
    expect(screen.getByText("Key saved for sync@x.iam.gserviceaccount.com.")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Test connection" }));
    expect(screen.getByText("Search Console: working")).toBeInTheDocument();
    expect(screen.getByText(/GA4: Google refused the report: add the service account's email/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Dry run" }));
    expect(screen.getByText(/nothing was kept. 10 pages read, 4 belong to an asset./)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Turn on" }));
    expect(state.calls).toEqual(["switch:true"]);
  });

  it("checks the next weeks without keeping anything, then fills three at a time and says how many are left", () => {
    state.calls = [];
    state.status = { ...state.status, has_key: true };
    show();
    fireEvent.click(screen.getByRole("button", { name: "Check the next weeks" }));
    expect(screen.getByText(/Checked, nothing kept. 5 weeks are not in yet. The next 3 would write 51 numbers./)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Fill the next 3 weeks" }));
    expect(screen.getByText("Filled 3 weeks. 2 left.")).toBeInTheDocument();
    expect(state.calls).toEqual(["backfill:true", "backfill:false"]);
  });

  it("saves the calculator event name", () => {
    state.calls = [];
    show();
    fireEvent.change(screen.getByLabelText("GA4 event name"), { target: { value: "roi_calc_done" } });
    fireEvent.click(screen.getAllByRole("button", { name: "Save" })[0]);
    expect(state.calls).toEqual(["event:roi_calc_done"]);
  });

  it("says nothing about the last sync until it is on or has run, then says how it went", () => {
    state.status = { ...state.status, enabled: false, last_synced_at: null };
    const view = render(<LastSynced />);
    expect(view.container).toBeEmptyDOMElement();
    view.unmount();
    state.status = { ...state.status, enabled: true, last_synced_at: "2026-11-17T05:30:00Z", last_week_start: "2026-11-09", last_status: "failed", last_error: "Google refused the report." };
    render(<LastSynced />);
    expect(screen.getByText(/Last synced from Google:.*week of.*It failed: Google refused the report\./)).toBeInTheDocument();
  });
});
