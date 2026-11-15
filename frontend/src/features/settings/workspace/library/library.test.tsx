import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { TooltipProvider } from "@/shared/ui";
import { PromptLibrary } from "../prompts/PromptLibrary";
import { BeaconFactsSection } from "./BeaconFactsSection";
import { SalesLibrarySection } from "./SalesLibrarySection";

const api = vi.hoisted(() => ({ library: null as unknown, facts: null as unknown, prompts: null as unknown, flowcharts: null as unknown, sync: vi.fn(), change: vi.fn(), folder: vi.fn(), folderSync: vi.fn(), saveFacts: vi.fn(), saveVersion: vi.fn(), activate: vi.fn() }));

vi.mock("@tanstack/react-query", async (load) => ({ ...(await load<object>()), useQueryClient: () => ({ setQueryData: vi.fn() }) }));
vi.mock("@/shared/api/generated/sales-library/sales-library", () => ({
  useGetSalesLibrary: () => ({ data: api.library, isLoading: false, error: null }), getGetSalesLibraryQueryKey: () => ["library"], syncSalesLibrary: api.sync, changeSalesLibrary: api.change, changePartnerFolder: api.folder, syncPartnerFolder: api.folderSync,
  useGetBeaconFacts: () => ({ data: api.facts, isLoading: false, error: null }), getGetBeaconFactsQueryKey: () => ["facts"], saveBeaconFacts: api.saveFacts,
})); // prettier-ignore
vi.mock("@/shared/api/generated/prompts/prompts", () => ({ useGetPromptFlowcharts: () => ({ data: api.flowcharts, isLoading: false, error: null }), useGetPromptLibrary: () => ({ data: api.prompts, isLoading: false, error: null }), getGetPromptLibraryQueryKey: () => ["prompts"], savePromptVersion: api.saveVersion, activatePromptVersion: api.activate }));

const props = { canEdit: true, me: { is_admin: true } as never };
const show = (node: React.ReactNode) => render(<TooltipProvider>{node}</TooltipProvider>);
const row = { id: "r1", motion: "M1", tab: "IAS", name: "Corporate deck", use: "After a demo", package: "All", status: "Live", link: "https://docs.google.com/d", audience: "client", link_ok: true, link_checked_at: null, removed_at: null, usable: true };
const proof = { id: "p1", industry: "HRMS", client: "Darwinbox", use_case: "Config", metric: "Time", impact: "92% faster", video_name: "Darwinbox - Config", video_link: "https://youtu.be/x", link_ok: true, link_checked_at: null };

beforeEach(() => {
  api.library = {
    can_edit: true, master_link: "https://docs.google.com/spreadsheets/d/master", templates_doc: null, reader: null, sync_pending: false, last_sync_at: "2026-11-03T16:00:00Z", last_sync_by: { id: "u1", name: "Annie" }, last_summary: { added: ["New one"], changed: [], removed: ["Old one"] }, last_error: null, last_checked_at: null, last_link_check_at: null, templates_exported_at: null,
    items: [row], proof_points: [proof], roi_inputs: 12, broken: [{ ...row, id: "r2", name: "ROI Survey", link_ok: false, usable: false }], broken_proof: [], log: [{ id: "l1", kind: "link", by: { id: "u1", name: "Annie" }, old_link: "a", new_link: "b", summary: {}, at: "2026-11-03T16:00:00Z" }],
    partner_folder: { link: null, reader: null, sync_pending: false, synced_at: null, checked_at: null, error: null, summary: {}, items: 0 },
  }; // prettier-ignore
  api.facts = { can_edit: true, categories: ["security_compliance", "company"], version: 2, facts: [{ category: "security_compliance", claim: "SOC 2 Type II", source: "Profile doc" }], fx: { GBP_USD: 1.34 }, versions: [{ version: 2, note: "First claims", by: { id: "u1", name: "Annie" }, at: "2026-11-03T16:00:00Z", count: 1 }] };
  api.prompts = {
    can_edit: true,
    prompts: [{ key: "deal.mom", title: "Follow-up or minutes", purpose: "After a meeting", step: "After meeting", flowchart_url: "https://x.example", channel: "email", sender: "AE", group: "deal", active_version: 2, versions: [
      { version: 2, status: "active", text: "Words", samples: [], example_output: "Example", change_note: "Shorter", by: { id: "u1", name: "Annie" }, at: "2026-11-03T16:00:00Z", performance: { sent: 41, replied: 19, positive_replies: 12, meetings_booked: 7, avg_hours_to_reply: 18.5 } },
      { version: 1, status: "retired", text: "Old", samples: [], example_output: null, change_note: "How it started", by: null, at: null, performance: { sent: 60, replied: 14, positive_replies: 6, meetings_booked: 3, avg_hours_to_reply: null } },
    ] }],
  }; // prettier-ignore
  api.flowcharts = { charts: [] };
  for (const mock of [api.sync, api.change, api.folder, api.folderSync, api.saveFacts, api.saveVersion, api.activate]) mock.mockReset().mockResolvedValue({});
});

describe("Settings → Sales Library", () => {
  it("shows the last sync and its changes, flags what's broken, and syncs", async () => {
    api.sync.mockResolvedValue(api.library);
    show(<SalesLibrarySection {...props} />);
    expect(screen.getByText(/by Annie/)).toBeInTheDocument();
    expect(screen.getByText(/1 added \(New one\)/)).toBeInTheDocument();
    expect(screen.getByText(/1 removed \(Old one\)/)).toBeInTheDocument();
    expect(screen.getByText("ROI Survey")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Sync now" }));
    await waitFor(() => expect(api.sync).toHaveBeenCalled());
  });

  it("starts with the Partnerships folder off, and saves one when an admin pastes it", async () => {
    api.folder.mockResolvedValue(api.library);
    show(<SalesLibrarySection {...props} />);
    expect(screen.getByText("Off: no folder set.")).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText(/^Folder/), { target: { value: " https://drive.google.com/drive/folders/1PartnersFolderXYZ " } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(api.folder).toHaveBeenCalledWith({ link: "https://drive.google.com/drive/folders/1PartnersFolderXYZ" }));
  });

  it("says what the Partnerships folder last did, and syncs it on request", async () => {
    api.library = { ...(api.library as object), partner_folder: { link: "https://drive.google.com/drive/folders/1PartnersFolderXYZ", reader: null, sync_pending: false, synced_at: "2026-11-14T10:00:00Z", checked_at: null, error: "Google wouldn't open the folder", summary: { added: ["Deck"], changed: [], removed: [] }, items: 1 } };
    api.folderSync.mockResolvedValue(api.library);
    show(<SalesLibrarySection {...props} />);
    expect(screen.getByText(/1 items in the Data room/)).toBeInTheDocument();
    expect(screen.getByText("Google wouldn't open the folder")).toBeInTheDocument();
    const syncButtons = screen.getAllByRole("button", { name: "Sync now" });
    fireEvent.click(syncButtons[1]);
    await waitFor(() => expect(api.folderSync).toHaveBeenCalled());
  });

  it("saves a new master link", async () => {
    api.change.mockResolvedValue(api.library);
    show(<SalesLibrarySection {...props} />);
    fireEvent.change(screen.getByLabelText(/Master Sales Library/), { target: { value: "https://docs.google.com/spreadsheets/d/new" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(api.change).toHaveBeenCalledWith({ master_link: "https://docs.google.com/spreadsheets/d/new", templates_doc: null }));
  });

  it("is read-only for someone who can't change it", () => {
    show(<SalesLibrarySection canEdit={false} me={{} as never} />);
    expect(screen.queryByRole("button", { name: "Sync now" })).not.toBeInTheDocument();
    expect(screen.getByLabelText(/Master Sales Library/)).toBeDisabled();
  });
});

describe("Settings → Beacon facts", () => {
  it("saves claims and the rate as a new version, and needs a note", async () => {
    api.saveFacts.mockResolvedValue(api.facts);
    show(<BeaconFactsSection {...props} />);
    expect(screen.getByDisplayValue("SOC 2 Type II")).toBeInTheDocument();
    expect(screen.getByText(/Version 2: First claims/)).toBeInTheDocument();
    const save = screen.getByRole("button", { name: "Save as a new version" });
    expect(save).toBeDisabled();
    fireEvent.click(screen.getByRole("button", { name: "Add a claim" }));
    fireEvent.change(screen.getByLabelText("Claim 2"), { target: { value: "Founded in 2020" } });
    fireEvent.change(screen.getByLabelText("GBP to USD"), { target: { value: "1.3" } });
    fireEvent.change(screen.getByLabelText("What changed"), { target: { value: "Added the founding date" } });
    fireEvent.click(save);
    await waitFor(() => expect(api.saveFacts).toHaveBeenCalled());
    const sent = api.saveFacts.mock.calls[0][0];
    expect(sent.facts).toHaveLength(2);
    expect(sent.fx.GBP_USD).toBe(1.3);
    expect(sent.note).toBe("Added the founding date");
  });

  it("says agents will claim nothing until there are claims", () => {
    api.facts = { ...(api.facts as object), facts: [] };
    show(<BeaconFactsSection {...props} />);
    expect(screen.getByText(/agents will claim nothing about Beacon/)).toBeInTheDocument();
  });
});

describe("Settings → Prompts, with versions", () => {
  it("shows the two flowcharts as pictures and links each prompt to its own", () => {
    api.flowcharts = { charts: [
      { key: "pre_meeting", title: "Pre-meeting flow", source_url: "https://drive.google.com/file/d/pre/view", image: "data:image/png;base64,AAAA", error: null },
      { key: "full_cycle", title: "Full cycle", source_url: "https://drive.google.com/file/d/full/view", image: null, error: "This chart couldn't be drawn here. The link opens its source." },
    ] }; // prettier-ignore
    show(<PromptLibrary canEdit />);
    expect(screen.getByRole("img", { name: "Pre-meeting flow flowchart", hidden: true })).toHaveAttribute("src", "data:image/png;base64,AAAA");
    expect(screen.getByText("This chart couldn't be drawn here. The link opens its source.")).toBeInTheDocument();
    expect(screen.getAllByRole("link", { name: /Open the source/, hidden: true }).map((link) => link.getAttribute("href"))).toEqual(["https://drive.google.com/file/d/pre/view", "https://drive.google.com/file/d/full/view"]);
  });

  it("shows each version's performance, saves a new one with a note, and goes back", async () => {
    api.saveVersion.mockResolvedValue(api.prompts);
    api.activate.mockResolvedValue(api.prompts);
    show(<PromptLibrary canEdit />);
    fireEvent.click(screen.getByRole("button", { name: "Open" }));
    const dialog = screen.getByRole("dialog");
    expect(within(dialog).getByText("deal.mom")).toBeInTheDocument();
    expect(within(dialog).getByText("41")).toBeInTheDocument();
    expect(within(dialog).getByText("18.5")).toBeInTheDocument();
    const save = within(dialog).getByRole("button", { name: "Save a new version" });
    expect(save).toBeDisabled();
    fireEvent.change(within(dialog).getByLabelText("The prompt"), { target: { value: "Better words" } });
    fireEvent.change(within(dialog).getByLabelText("What changed, and why"), { target: { value: "Too long before" } });
    fireEvent.click(save);
    await waitFor(() => expect(api.saveVersion).toHaveBeenCalledWith("deal.mom", expect.objectContaining({ text: "Better words", change_note: "Too long before", status: "active" })));
    fireEvent.click(screen.getByRole("button", { name: "Open" }));
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Make active" }));
    await waitFor(() => expect(api.activate).toHaveBeenCalledWith("deal.mom", 1));
  });

  it("lets an editor who is not an admin change Sales' library but not the Partnerships folder", () => {
    api.library = { ...(api.library as object), partner_folder: { link: "https://drive.google.com/drive/folders/1PartnersFolderXYZ", reader: null, sync_pending: false, synced_at: null, checked_at: null, error: null, summary: {}, items: 0 } };
    show(<SalesLibrarySection canEdit me={{ is_admin: false } as never} />);
    expect(screen.getByLabelText(/^Folder/)).toBeDisabled();
    expect(screen.getAllByRole("button", { name: "Sync now" })).toHaveLength(1);
  });
});
