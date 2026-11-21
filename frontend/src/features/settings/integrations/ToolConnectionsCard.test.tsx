import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { ToolConnectionsCard } from "./ToolConnectionsCard";

const state = vi.hoisted(() => ({
  tool: { tool: "brevo", label: "Brevo (email)", about: "Reads sent-campaign statistics.", cadence: "daily", enabled: false, ready: false, csv_fallback: "Type the numbers in the Control panel.", last_synced_at: null, last_period: null, last_status: null, last_error: null, recent: [], fields: [{ name: "api_key", label: "Brevo API key (v3)", secret: true, saved: false, value: null }] } as Record<string, unknown>,
  canSave: true,
  tested: { ok: true, message: "working: Beacon" } as { ok: boolean; message: string },
  calls: [] as string[],
  dry: { period: "2026-11-16", numbers: {}, written: 8, skipped_manual: 1 } as Record<string, unknown>,
}));
vi.mock("@/shared/api/generated/marketing-tool-connections/marketing-tool-connections", () => ({
  getListToolConnectionsQueryKey: () => ["tools"],
  useListToolConnections: () => ({ isPending: false, isError: false, data: { items: [state.tool], can_save_secrets: state.canSave } }),
  useSaveToolValues: () => ({ isPending: false, mutate: (v: { data: { values: Record<string, string> } }, o: { onSuccess: () => void }) => { state.calls.push(`save:${JSON.stringify(v.data.values)}`); o.onSuccess(); } }),
  useTestToolConnection: () => ({ isPending: false, mutate: (_v: unknown, o: { onSuccess: (r: unknown) => void }) => o.onSuccess(state.tested) }),
  useDryRunTool: () => ({ isPending: false, mutate: (v: { tool: string; params?: { days: number } }, o: { onSuccess: (r: unknown) => void }) => { state.calls.push(`dry:${v.tool}:${v.params?.days ?? "-"}`); o.onSuccess(state.dry); } }),
  useRecotapTierStatus: () => ({ isPending: false, isError: false, data: { enabled: false, accounts_with_tier: 3 } }),
  useSwitchRecotapTier: () => ({ isPending: false, mutate: (v: { data: { enabled: boolean } }, o: { onSuccess: () => void }) => { state.calls.push(`tier:${v.data.enabled}`); o.onSuccess(); } }),
  useRecotapFeedStatus: () => ({ isPending: false, isError: false, data: { enabled: false, accounts_pulled: 120 } }),
  useSwitchRecotapFeed: () => ({ isPending: false, mutate: (v: { data: { enabled: boolean } }, o: { onSuccess: () => void }) => { state.calls.push(`feed:${v.data.enabled}`); o.onSuccess(); } }),
  getRecotapFeedStatusQueryKey: () => ["feed"],
  getRecotapTierStatusQueryKey: () => ["tier"],
  useRefreshTool: () => ({ isPending: false, mutate: (v: { tool: string }, o: { onSuccess: () => void }) => { state.calls.push(`refresh:${v.tool}`); o.onSuccess(); } }),
  useSwitchTool: () => ({ isPending: false, mutate: (v: { data: { enabled: boolean } }, o: { onSuccess: () => void }) => { state.calls.push(`switch:${v.data.enabled}`); o.onSuccess(); } }),
}));

vi.mock("./GoogleSyncCard", () => ({ GoogleSyncCard: () => null }));
vi.mock("./BrevoLists", () => ({ BrevoLists: () => null }));
vi.mock("./RedditConnect", () => ({ RedditConnect: () => null }));

const show = () => render(<QueryClientProvider client={new QueryClient()}><ToolConnectionsCard /></QueryClientProvider>);

describe("ToolConnectionsCard", () => {
  it("starts Off with the switch locked, saves a key write-only, and clears the box", () => {
    state.calls = [];
    show();
    expect(screen.getByText(/Brevo \(email\)/)).toBeInTheDocument();
    expect(screen.getAllByRole("button", { name: "Turn on" })[0]).toBeDisabled(); // Brevo is first; the Recotap switches below it are separate cards
    expect(screen.getByRole("button", { name: "Test connection" })).toBeDisabled();
    fireEvent.change(screen.getByLabelText("Brevo API key (v3)"), { target: { value: "xkeysib-1" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(state.calls).toEqual(['save:{"api_key":"xkeysib-1"}']);
    expect((screen.getByLabelText("Brevo API key (v3)") as HTMLInputElement).value).toBe("");
  });

  it("shows what the last real run read and wrote, the AI answers counts too", () => {
    const before = state.tool;
    state.tool = { ...state.tool, enabled: true, last_synced_at: "2026-11-19T00:09:00Z", last_period: "2026-11-09", last_status: "ok", recent: [{ period: "2026-11-09", kind: "manual", status: "ok", finished_at: "2026-11-19T00:09:00Z", counts: { written: 1, skipped_manual: 0, aeo_answers_read: 300, aeo_engines: 3, aeo_numbers_written: 16, aeo_skipped: 0 } }] };
    show();
    expect(screen.getByText(/It worked\. 1 number written \(0 left alone because someone entered them\)\. AI answers: 300 answers read across 3 engines; 16 engine numbers written, 0 skipped\./)).toBeInTheDocument();
    state.tool = before;
  });

  it("tests, shows a dry run that keeps nothing, and turns on once saved", () => {
    state.calls = [];
    state.tool = { ...state.tool, ready: true, fields: [{ name: "api_key", label: "Brevo API key (v3)", secret: true, saved: true, value: null }] };
    show();
    fireEvent.click(screen.getByRole("button", { name: "Test connection" }));
    expect(screen.getByText("working: Beacon")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Dry run" }));
    expect(screen.getByText(/nothing was kept. It would write 8 numbers \(1 left alone because someone entered them\)/)).toBeInTheDocument();
    fireEvent.click(screen.getAllByRole("button", { name: "Turn on" })[0]);
    expect(state.calls).toEqual(["dry:brevo:-", "switch:true"]);
  });

  it("says Framer reads no numbers instead of offering a dry run", () => {
    const before = state.tool;
    state.tool = { ...state.tool, tool: "framer", label: "Framer (website)", ready: true };
    show();
    expect(screen.getByText("Framer reads no numbers: nothing to dry-run.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Dry run" })).toBeNull();
    state.tested = { ok: false, message: "Framer's project did not become ready (Framer's side). Open the project once in Framer and try again." };
    fireEvent.click(screen.getByRole("button", { name: "Test connection" }));
    expect(screen.getByText(/Framer's project didn't open: Framer's project did not/)).toBeInTheDocument();
    expect(screen.queryByText(/Not working/)).toBeNull();
    state.tested = { ok: true, message: "working: Beacon" };
    state.tool = before;
  });

  it("offers Refresh only while the sync is on, and shows what a dry run would bring in as people", () => {
    state.calls = [];
    state.canSave = true;
    state.tool = { ...state.tool, ready: true, enabled: false, fields: [{ name: "api_key", label: "Brevo API key (v3)", secret: true, saved: true, value: null }] };
    const off = show();
    expect(screen.queryByRole("button", { name: "Refresh" })).toBeNull();
    off.unmount();
    state.tool = { ...state.tool, enabled: true };
    show();
    fireEvent.click(screen.getByRole("button", { name: "Refresh" }));
    expect(state.calls).toEqual(["refresh:brevo"]);
  });

  it("lead forms: picks how far back a dry run looks and shows what it found in words, not the generic numbers line", () => {
    state.calls = [];
    const before = { tool: state.tool, dry: state.dry };
    state.tool = { ...state.tool, tool: "linkedin_leads", label: "LinkedIn (lead forms)", ready: true, enabled: false, fields: [] };
    state.dry = { period: "2026-11-13", numbers: { leads_new: 0, leads_existing: 0 }, written: 0, skipped_manual: 0, notes: ["Looks at responses submitted since 13 Nov 2026 00:00 UTC.", "Switch off: 'Pull LinkedIn lead form leads' (Lead automation) is off, so a run adds nothing."] };
    show();
    fireEvent.change(screen.getByLabelText("Dry run looks back"), { target: { value: "30" } });
    fireEvent.click(screen.getAllByRole("button", { name: "Dry run" })[0]);
    expect(state.calls).toEqual(["dry:linkedin_leads:30"]);
    expect(screen.getByText(/Switch off: 'Pull LinkedIn lead form leads'/)).toBeInTheDocument();
    expect(screen.queryByText(/event leads/)).toBeNull();
    expect(screen.queryByText(/would write 0 numbers/)).toBeNull();
    state.tool = before.tool;
    state.dry = before.dry;
  });

  it("lead forms: shows the start point rule up front, before and after it is set, and explains Refresh", () => {
    const before = state.tool;
    state.tool = { ...state.tool, tool: "linkedin_leads", label: "LinkedIn (lead forms)", ready: true, enabled: true, fields: [], pull_since: null };
    const first = show();
    expect(screen.getByText(/Start point: not set yet\. The first real run \(every day at 06:00 IST\) sets it and imports nothing\. Only responses submitted after the start point are ever imported; earlier ones are not \(the CSV upload still takes them\)\./)).toBeInTheDocument();
    expect(screen.getByText(/Refresh reads new responses now, on the live path, and works like the daily 06:00 IST run/)).toBeInTheDocument();
    expect(screen.getByText("On").tagName).toBe("SPAN"); // a badge of its own, not text run into the title
    first.unmount();
    state.tool = { ...state.tool, pull_since: "2026-11-20T19:30:00Z" };
    show();
    expect(screen.getByText(/Start point: 21 Nov 2026, 1:00 am IST\. Only responses submitted after it are imported\./i)).toBeInTheDocument();
    state.tool = before;
  });

  it("warns when the CRM has no encryption key and will not save a secret", () => {
    state.canSave = false;
    state.tool = { ...state.tool, ready: false, fields: [{ name: "api_key", label: "Brevo API key (v3)", secret: true, saved: false, value: null }] };
    show();
    expect(screen.getByText(/no encryption key set/)).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Brevo API key (v3)"), { target: { value: "k" } });
    expect(screen.getByRole("button", { name: "Save" })).toBeDisabled();
  });

  it("shows the Recotap tier switch Off with the count, and turns it on", () => {
    state.calls = [];
    show();
    expect(screen.getByText(/Recotap: send the ABM tier/)).toBeInTheDocument();
    expect(screen.getByText("3 accounts have a tier now.")).toBeInTheDocument();
    const buttons = screen.getAllByRole("button", { name: "Turn on" });
    fireEvent.click(buttons[buttons.length - 2]); // Brevo, then the tier card, then the daily-numbers card
    expect(state.calls).toEqual(["tier:true"]);
  });

  it("shows the Recotap daily numbers switch Off with the count, and turns it on", () => {
    state.calls = [];
    show();
    expect(screen.getByText(/Recotap: daily numbers and signals/)).toBeInTheDocument();
    expect(screen.getByText("120 Recotap accounts are in the CRM now.")).toBeInTheDocument();
    const buttons = screen.getAllByRole("button", { name: "Turn on" });
    fireEvent.click(buttons[buttons.length - 1]);
    expect(state.calls).toEqual(["feed:true"]);
  });

  it("shows the optional Name field on every card and saves it like any non-secret value", () => {
    state.calls = [];
    const before = state.tool;
    state.tool = { ...state.tool, fields: [...(state.tool.fields as unknown[]), { name: "display_name", label: "Name (shown on Workflows > Connections)", secret: false, saved: false, value: null }] } as typeof state.tool;
    show();
    fireEvent.change(screen.getByLabelText("Name (shown on Workflows > Connections)"), { target: { value: "Beacon newsletter" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(state.calls).toEqual(['save:{"display_name":"Beacon newsletter"}']);
    state.tool = before;
  });
});
