import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { GoogleSyncTab, LastSynced } from "./GoogleSyncTab";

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
  useGoogleSyncDryRun: () => ({
    isPending: false,
    mutate: (_v: unknown, o: { onSuccess: (r: unknown) => void }) =>
      o.onSuccess({ week_start: "2026-11-09", week_end: "2026-11-15", dry_run: true, pages_read: 10, pages_matched: 4, page_rows_written: 30, page_rows_skipped_manual: 1, site_rows_written: 7, site_rows_skipped_manual: 0, unmatched: [{ page: "beacon.li/no-asset", clicks: 5, sessions: 0 }], site: {} }),
  }),
}));
vi.mock("./forms", () => ({ problem: (_e: unknown, d: string) => d }));

const show = () => render(<QueryClientProvider client={new QueryClient()}><GoogleSyncTab /></QueryClientProvider>);

describe("GoogleSyncTab", () => {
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
