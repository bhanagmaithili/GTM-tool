import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { InboxesOverview, InboxView, MeRead } from "@/shared/api/generated/model";
import { InboxesSection } from "./InboxesSection";

const api = vi.hoisted(() => ({ data: null as unknown, connect: vi.fn(), change: vi.fn(), disconnect: vi.fn(), refresh: vi.fn(), resume: vi.fn(), waive: vi.fn(), signature: vi.fn(), testMail: vi.fn(), setQueryData: vi.fn() }));

vi.mock("@tanstack/react-query", async (load) => ({ ...(await load<object>()), useQueryClient: () => ({ setQueryData: api.setQueryData, invalidateQueries: vi.fn() }) }));
vi.mock("./MainMailboxCard", () => ({ MainMailboxCard: () => null }));
vi.mock("./AliasPicker", () => ({ AliasPicker: () => null }));
vi.mock("./RepLearningCard", () => ({ RepLearningCard: () => null }));
vi.mock("@/shared/api/generated/outreach/outreach", () => ({
  useGetOutreachInboxes: () => ({ data: api.data, isLoading: false, error: null }),
  getGetOutreachInboxesQueryKey: () => ["inboxes"],
  connectOutreachInbox: api.connect,
  changeOutreachInbox: api.change,
  disconnectOutreachInbox: api.disconnect,
  refreshOutreachInboxSignature: api.refresh,
  changeOutreachInboxSignature: api.signature,
  sendOutreachInboxTestMail: api.testMail,
  resumeOutreachInbox: api.resume,
  waiveOutreachInboxWarmup: api.waive,
}));

const inbox = (fields: Partial<InboxView> = {}): InboxView => ({
  id: "i1", email: "ada@trybeacon.co", owner: { id: "me", name: "Ada" }, status: "active", warmup_started_at: "2026-08-01T00:00:00Z", can_send_from: "2026-08-22T00:00:00Z", warmup_waived: false, daily_cap: null, cap_today: 25, sent_today: 4, sent_today_manual: 1, sent_7d: 40, bounces_7d: 1,
  paused_reason: null, last_error: null, signature: "Ada Rep\nBeacon", last_synced_at: "2026-10-30T12:00:00Z", can_change: true, ...fields,
}); // prettier-ignore
const overview = (fields: Partial<InboxesOverview> = {}): InboxesOverview => ({ connect_blocked: null, default_cap: 30, domains: ["trybeacon.co"], is_admin: false, inboxes: [inbox()], ...fields });
const page = () => render(<InboxesSection canEdit me={{ id: "me" } as MeRead} />);

describe("Settings: My outreach inboxes", () => {
  beforeEach(() => {
    for (const mock of [api.connect, api.change, api.disconnect, api.refresh, api.resume, api.waive, api.signature, api.testMail, api.setQueryData]) mock.mockReset();
    api.data = overview();
  });

  it("says which main mailbox an alias sends through", () => {
    api.data = overview({ inboxes: [inbox({ email: "ada@beaconli.com", kind: "alias", sends_through: "ada@beacon.li" })] });
    page();
    expect(screen.getByText("Alias, sent through ada@beacon.li")).toBeTruthy();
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

  it("lets someone write their own signature, and keeps it only when they save", async () => {
    api.signature.mockResolvedValue(overview());
    page();
    const box = screen.getByLabelText("Signature for ada@trybeacon.co") as HTMLTextAreaElement;
    expect(box.value).toBe("Ada Rep\nBeacon");
    expect((screen.getByRole("button", { name: "Save" }) as HTMLButtonElement).disabled).toBe(true);
    fireEvent.change(box, { target: { value: "**Ada** Rep" } });
    expect(api.signature).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(api.signature).toHaveBeenCalledWith("i1", { signature: "**Ada** Rep" }));
  });

  it("sends a test to its owner, keeping what's on the screen first, and shows that it went", async () => {
    api.signature.mockResolvedValue(overview());
    api.testMail.mockResolvedValue({ to: "ada.rep@beacon.li", sent_from: "ada@trybeacon.co" });
    page();
    fireEvent.change(screen.getByLabelText("Signature for ada@trybeacon.co"), { target: { value: "New one" } });
    fireEvent.click(screen.getByRole("button", { name: /Send test mail/ }));
    expect((await screen.findByRole("status")).textContent).toMatch(/Test sent to ada\.rep@beacon\.li from ada@trybeacon\.co/);
    expect(api.signature).toHaveBeenCalledWith("i1", { signature: "New one" });
    expect(api.testMail).toHaveBeenCalledWith("i1");
  });

  it("doesn't offer a test from a warming inbox, and says why", () => {
    api.data = overview({ inboxes: [inbox({ status: "warming" })] });
    page();
    expect((screen.getByRole("button", { name: /Send test mail/ }) as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getAllByText(/nothing goes from it through the CRM/).length).toBeGreaterThan(0);
  });

  it("doesn't offer a test from someone else's inbox", () => {
    api.data = overview({ is_admin: true, inboxes: [inbox({ owner: { id: "other", name: "Bo" } })] });
    page();
    expect(screen.queryByRole("button", { name: /Send test mail/ })).toBeNull();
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

  it("says an inbox that can't send today can send none, and says the reason once", () => {
    api.data = overview({ inboxes: [inbox({ status: "paused", cap_today: 0, paused_reason: "Over the line.", last_error: "Over the line." })] });
    page();
    expect(screen.getByText("5 of 0")).toBeTruthy();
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

  it.each(["warming", "paused", "disconnected"])("shows 0 of 0 for a %s inbox that has sent nothing", (status) => {
    api.data = overview({ inboxes: [inbox({ status, cap_today: 0, sent_today: 0, sent_today_manual: 0 })] });
    page();
    expect(screen.getByText("0 of 0")).toBeTruthy();
  });

  it("has no Today line for an alias only found in Gmail", () => {
    api.data = overview({ inboxes: [inbox({ status: "found", kind: "alias", cap_today: 0, sent_today: 0, sent_today_manual: 0 })] });
    page();
    expect(screen.queryByText("0 of 0")).toBeNull();
    expect(screen.queryByText("Today")).toBeNull();
  });

  it("tells a rep since when an inbox with its warm-up skipped has been sending, without the part about changing the date", () => {
    api.data = overview({ inboxes: [inbox({ warmup_waived: true, warmup_started_at: "2026-11-05T00:00:00Z", can_send_from: "2026-11-05T12:00:00Z" })] });
    page();
    expect(screen.getByText(/^Warm-up skipped\. Sending since .*2026; the ramp counts from that day\.$/)).toBeTruthy();
    expect(screen.queryByText(/only changes this/)).toBeNull();
    expect(screen.queryByText(/An admin skipped/)).toBeNull();
  });

  it("tells an admin when a warm-up date would change what a skipped inbox sends", () => {
    api.data = overview({ is_admin: true, inboxes: [inbox({ warmup_waived: true, warmup_started_at: "2026-11-05T00:00:00Z", can_send_from: "2026-11-05T12:00:00Z" })] });
    page();
    expect(screen.getByText(/^Warm-up skipped\. Sending since .*2026; the ramp counts from that day\. A warm-up date only changes this if its 21 days end before then\.$/)).toBeTruthy();
  });

  it("says the warm-up date decides when its 21 days ended before the skip, as that calendar day", () => {
    api.data = overview({ is_admin: true, inboxes: [inbox({ warmup_waived: true, warmup_started_at: "2026-09-01T00:00:00Z", can_send_from: "2026-09-22T00:00:00Z" })] });
    page();
    expect(screen.getByText(/^Warm-up skipped\. Sending since .*22.*2026, 21 days after its warm-up date; the ramp counts from that day\.$/)).toBeTruthy();
    expect(screen.queryByText(/only changes this/)).toBeNull();
  });

  it("shows a warm-up date an admin picked as that calendar day, and one stamped at connect as its real time", () => {
    api.data = overview({ inboxes: [inbox({ warmup_started_at: "2026-09-01T00:00:00Z", can_send_from: "2026-09-22T00:00:00Z" })] });
    const { unmount } = page();
    expect(screen.getByText(/^Warm-up started .*\b0?1\b.*2026\.$/)).toBeTruthy();
    unmount();
    api.data = overview({ inboxes: [inbox({ warmup_started_at: "2026-09-01T12:00:00Z", can_send_from: "2026-09-22T12:00:00Z" })] });
    page();
    expect(screen.getByText(/^Warm-up started .*\b0?1\b.*2026\.$/)).toBeTruthy();
  });

  it("offers an admin no warm-up date after their own today", () => {
    api.data = overview({ is_admin: true });
    page();
    const today = new Date();
    const local = `${today.getFullYear()}-${String(today.getMonth() + 1).padStart(2, "0")}-${String(today.getDate()).padStart(2, "0")}`;
    expect((screen.getByLabelText("Warm-up start for ada@trybeacon.co") as HTMLInputElement).max).toBe(local);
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
