import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { InboxesOverview, InboxView, MeRead } from "@/shared/api/generated/model";
import { InboxesSection } from "./InboxesSection";

const api = vi.hoisted(() => ({ data: null as unknown, connect: vi.fn(), change: vi.fn(), disconnect: vi.fn(), refresh: vi.fn(), resume: vi.fn(), waive: vi.fn(), setQueryData: vi.fn() }));

vi.mock("@tanstack/react-query", async (load) => ({ ...(await load<object>()), useQueryClient: () => ({ setQueryData: api.setQueryData }) }));
vi.mock("@/shared/api/generated/outreach/outreach", () => ({
  useGetOutreachInboxes: () => ({ data: api.data, isLoading: false, error: null }),
  getGetOutreachInboxesQueryKey: () => ["inboxes"],
  connectOutreachInbox: api.connect,
  changeOutreachInbox: api.change,
  disconnectOutreachInbox: api.disconnect,
  refreshOutreachInboxSignature: api.refresh,
  resumeOutreachInbox: api.resume,
  waiveOutreachInboxWarmup: api.waive,
}));

const inbox = (fields: Partial<InboxView> = {}): InboxView => ({
  id: "i1", email: "ada@trybeacon.co", owner: { id: "me", name: "Ada" }, status: "active", warmup_started_at: "2026-08-01T00:00:00Z", can_send_from: "2026-08-22T00:00:00Z", warmup_waived: false, daily_cap: null, cap_today: 25, sent_today: 4, sent_today_manual: 1, sent_7d: 40, bounces_7d: 1,
  paused_reason: null, last_error: null, signature: "Ada Rep\nBeacon", last_synced_at: "2026-10-30T12:00:00Z", can_change: true, ...fields,
}); // prettier-ignore
const overview = (fields: Partial<InboxesOverview> = {}): InboxesOverview => ({ connect_blocked: null, max_inboxes: 2, default_cap: 30, domains: ["trybeacon.co"], is_admin: false, inboxes: [inbox()], ...fields });
const page = () => render(<InboxesSection canEdit me={{ id: "me" } as MeRead} />);

describe("Settings: My outreach inboxes", () => {
  beforeEach(() => {
    for (const mock of [api.connect, api.change, api.disconnect, api.refresh, api.resume, api.waive, api.setQueryData]) mock.mockReset();
    api.data = overview();
  });

  it("shows what an inbox has done today, and never offers an admin's controls to a rep", () => {
    page();
    expect(screen.getByText("Sending")).toBeTruthy();
    expect(screen.getByText("5 of 25")).toBeTruthy();
    expect(screen.getByText("40 sent, 1 bounced")).toBeTruthy();
    expect(screen.getByText(/Ada Rep/)).toBeTruthy();
    expect(screen.queryByLabelText(/Warm-up start/)).toBeNull();
    expect(screen.queryByLabelText(/Cap for/)).toBeNull();
    expect(screen.queryByRole("button", { name: "Resume" })).toBeNull();
  });

  it("says why connecting isn't possible", () => {
    api.data = overview({ connect_blocked: "An admin has to list the outreach domains in Settings → Outreach first." });
    page();
    expect((screen.getByRole("button", { name: /Connect an inbox/ }) as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getByText(/list the outreach domains/)).toBeTruthy();
  });

  it("sends someone to Google to connect", async () => {
    const assign = vi.fn();
    vi.stubGlobal("location", { ...window.location, assign });
    api.connect.mockResolvedValue({ url: "https://accounts.google.com/o/oauth2/v2/auth?state=x" });
    page();
    fireEvent.click(screen.getByRole("button", { name: /Connect an inbox/ }));
    await waitFor(() => expect(assign).toHaveBeenCalledWith("https://accounts.google.com/o/oauth2/v2/auth?state=x"));
    vi.unstubAllGlobals();
  });

  it("doesn't read as a limit when an inbox can't send, and says the reason once", () => {
    api.data = overview({ inboxes: [inbox({ status: "paused", cap_today: 0, paused_reason: "Over the line.", last_error: "Over the line." })] });
    page();
    expect(screen.getByText("5 sent")).toBeTruthy();
    expect(screen.getAllByText(/Over the line/)).toHaveLength(1);
  });

  it("an admin sees the cap an inbox is really on", () => {
    api.data = overview({ is_admin: true });
    page();
    expect((screen.getByLabelText("Cap for ada@trybeacon.co") as HTMLInputElement).value).toBe("30");
  });

  it("says when a warming inbox can start", () => {
    api.data = overview({ inboxes: [inbox({ status: "warming", cap_today: 0, can_send_from: "2026-11-20T12:00:00Z" })] });
    page();
    expect(screen.getByText("Warming up")).toBeTruthy();
    expect(screen.getByText(/Can send campaign email from .*2026/)).toBeTruthy();
  });

  it("an admin can resume, skip a warm-up, and sees everyone's", async () => {
    api.resume.mockResolvedValue(overview());
    api.waive.mockResolvedValue(overview());
    api.data = overview({ is_admin: true, inboxes: [inbox({ id: "i2", email: "bo@trybeacon.co", owner: { id: "bo", name: "Bo" }, status: "paused", paused_reason: "3 bounces in 40 sends.", can_change: true }), inbox({ id: "i3", email: "cy@trybeacon.co", owner: { id: "cy", name: "Cy" }, status: "warming" })] });
    page();
    expect(screen.getByText("Everyone else's")).toBeTruthy();
    expect(screen.getByText(/3 bounces in 40 sends/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Resume" }));
    await waitFor(() => expect(api.resume).toHaveBeenCalledWith("i2"));
    fireEvent.click(screen.getByRole("button", { name: "Skip warm-up" }));
    await waitFor(() => expect(api.waive).toHaveBeenCalledWith("i3"));
  });

  it("asks before disconnecting", async () => {
    api.disconnect.mockResolvedValue(overview({ inboxes: [inbox({ status: "disconnected" })] }));
    page();
    fireEvent.click(screen.getByRole("button", { name: /Disconnect/ }));
    expect(api.disconnect).not.toHaveBeenCalled();
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Disconnect" }));
    await waitFor(() => expect(api.disconnect).toHaveBeenCalledWith("i1"));
    await waitFor(() => expect(api.setQueryData).toHaveBeenCalled());
  });
});
