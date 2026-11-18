import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { MeRead, NotificationsOverview, RuleView } from "@/shared/api/generated/model";
import { TooltipProvider } from "@/shared/ui";
import { NotificationsSection } from "./NotificationsSection";
import { bodyOf, parseEmailList, ruleProblem, BLANK_RULE } from "./ruleDraft";

const api = vi.hoisted(() => ({
  view: null as unknown, sends: [] as unknown[], saveSettings: vi.fn(), addSpace: vi.fn(), saveSpace: vi.fn(), testSpace: vi.fn(), deleteSpace: vi.fn(), switchRule: vi.fn(), testRule: vi.fn(async () => ({ queued: 1, detail: "Test queued." })), addRule: vi.fn(), saveRule: vi.fn(), deleteRule: vi.fn(),
}));

vi.mock("@tanstack/react-query", async (load) => ({ ...(await load<object>()), useQueryClient: () => ({ setQueryData: vi.fn() }) }));
vi.mock("@/shared/api/generated/notifications/notifications", () => ({
  useGetNotifications: () => ({ data: api.view, isLoading: false, error: null }),
  useListNotificationSends: () => ({ data: { items: api.sends, total: api.sends.length }, isLoading: false, error: null }),
  getGetNotificationsQueryKey: () => ["notifications"],
  saveNotificationSettings: api.saveSettings,
  addChatSpace: api.addSpace,
  saveChatSpace: api.saveSpace,
  testChatSpace: api.testSpace,
  deleteChatSpace: api.deleteSpace,
  switchNotificationRule: api.switchRule,
  testNotificationRule: api.testRule,
  addNotificationRule: api.addRule,
  saveNotificationRule: api.saveRule,
  deleteNotificationRule: api.deleteRule,
}));
vi.mock("./DealLadderCard", () => ({ DealLadderCard: () => null }));
vi.mock("@/shared/api/generated/team/team", () => ({ useListTeamMembers: () => ({ data: [{ id: "u1", name: "Ada", email: "ada@beacon.li", role: "ae" }] }) }));
vi.mock("@/shared/api/generated/deals/deals", () => ({ useGetDealOptions: () => ({ data: { stages: [{ id: "cold", label: "Cold" }] } }) }));

const rule = (fields: Partial<RuleView> = {}): RuleView => ({ id: "r1", key: "high_intent_alert", name: "High-intent alert", event: "intent.high_trigger", enabled: true, exclusive: true, filters: { owner: "has" }, chat_space_id: "s1", send_email: true, recipients: { owner: true }, tags: { owner: true }, timing: "instant", schedule: { time: "09:00", timezone: "UTC", weekday: 0 }, dedupe_hours: 336, followup_hours: 48, chat_template: "🔥 {company}", email_subject: "High intent: {company}", email_template: "{company}", last_run_on: null, problem: null, ...fields });
const overview = (fields: Partial<NotificationsOverview> = {}): NotificationsOverview => ({
  can_edit: true, production: true, report_sender: "reports@beacon.li", sender_options: [{ email: "annie@beacon.li", label: "annie@beacon.li" }], settings: { paused: false, fallback_emails: ["rakesh@beacon.li"], sales_reviewers: [], partner_reviewers: [], sender_mailbox: null, chat_user_ids: {} },
  spaces: [{ id: "s1", key: "high_intent", name: "High Intent Leads", enabled: true, has_webhook: true, uses_server_webhook: false, allowed_here: true }, { id: "s2", key: "demos_tomorrow", name: "Demos tomorrow", enabled: true, has_webhook: true, uses_server_webhook: true, allowed_here: true }, { id: "s3", key: null, name: "Extra", enabled: true, has_webhook: false, uses_server_webhook: false, allowed_here: false }],
  rules: [rule(), rule({ id: "r2", key: "demos_tomorrow", name: "Demos tomorrow digest", event: "demos.digest", chat_space_id: "s2", send_email: false, schedule: { time: "18:00", timezone: "Asia/Kolkata", weekday: 0 } }), rule({ id: "r3", key: null, name: "Custom", event: "research.ready", chat_space_id: null, problem: "This emails nobody yet." })],
  events: [{ key: "intent.high_trigger", label: "A high-intent trigger", description: "Found something.", tokens: ["company", "trigger"], scheduled: null }, { key: "demos.digest", label: "Tomorrow's demos", description: "Meetings.", tokens: [], scheduled: "daily" }, { key: "research.ready", label: "Research is ready", description: "Done.", tokens: ["section"], scheduled: null }, { key: "run.problem", label: "A run failed", description: "Failed.", tokens: ["motion"], scheduled: null }],
  failed_last_day: 0, ...fields,
}); // prettier-ignore

function show(canEdit = true) {
  render(
    <TooltipProvider>
      <NotificationsSection canEdit={canEdit} me={{} as MeRead} />
    </TooltipProvider>,
  );
}

const ruleRow = (name: string) => screen.getByText(name).closest("div.px-4") as HTMLElement;
const spaceRow = (name: string) => within(cardOf("Chat spaces")).getByText(name).parentElement?.parentElement as HTMLElement;
const cardOf = (title: string) => screen.getByRole("heading", { name: title }).parentElement?.parentElement?.parentElement as HTMLElement;

describe("Settings: Notifications", () => {
  beforeEach(() => {
    api.view = overview();
    api.sends = [];
    Object.values(api).forEach((value) => (typeof value === "function" && "mockClear" in value ? (value as ReturnType<typeof vi.fn>).mockClear() : undefined));
    api.saveSettings.mockResolvedValue(overview());
    api.saveSpace.mockResolvedValue(overview());
    api.switchRule.mockResolvedValue(overview());
    api.addRule.mockResolvedValue(overview());
    api.saveRule.mockResolvedValue(overview());
    api.deleteRule.mockResolvedValue(overview());
    api.testSpace.mockResolvedValue({ ok: true, detail: "Posted." });
  });

  it("pauses everything from one switch", async () => {
    show();
    fireEvent.click(screen.getByRole("switch", { name: "On" }));
    fireEvent.click(screen.getAllByRole("button", { name: /Save/ })[0]);
    await waitFor(() => expect(api.saveSettings).toHaveBeenCalledWith(expect.objectContaining({ paused: true })));
  });

  it("offers the report sender and connected mailboxes", () => {
    show();
    const select = screen.getByLabelText("Send from") as HTMLSelectElement;
    expect([...select.options].map((option) => option.text)).toEqual(["Report Sender (reports@beacon.li)", "annie@beacon.li"]);
  });

  it("warns outside production", () => {
    api.view = overview({ production: false });
    show();
    expect(screen.getByText(/This isn't production/)).toBeTruthy();
  });

  it("shows each space's state, never its address, and tests it", async () => {
    show();
    expect(screen.getByText("Using the server's webhook")).toBeTruthy();
    expect(screen.getByText("No webhook")).toBeTruthy();
    const buttons = screen.getAllByRole("button", { name: "Send test message" }) as HTMLButtonElement[];
    expect(buttons[2].disabled).toBe(true);
    fireEvent.click(buttons[0]);
    await waitFor(() => expect(api.testSpace).toHaveBeenCalledWith("s1"));
  });

  it("only offers to delete a space that's nobody's starting point", () => {
    show();
    expect(within(spaceRow("Extra")).getByRole("button", { name: "Delete" })).toBeTruthy();
    expect(within(spaceRow("High Intent Leads")).queryByRole("button", { name: "Delete" })).toBeNull();
  });

  it("keeps a saved webhook unless a new one's pasted", async () => {
    show();
    fireEvent.click(within(spaceRow("High Intent Leads")).getByRole("button", { name: "Edit" }));
    const dialog = screen.getByRole("dialog");
    expect(within(dialog).getByText(/never shown again/)).toBeTruthy();
    fireEvent.click(within(dialog).getByRole("button", { name: "Save" }));
    await waitFor(() => expect(api.saveSpace).toHaveBeenCalledWith("s1", { name: "High Intent Leads", enabled: true, webhook_url: null }));
  });

  it("lists rules with how they run and what stops them", () => {
    show();
    expect(within(ruleRow("High-intent alert")).getByText(/A high-intent trigger · Right away/)).toBeTruthy();
    expect(within(ruleRow("Demos tomorrow digest")).getByText(/Daily, 18:00 Asia\/Kolkata/)).toBeTruthy();
    expect(within(ruleRow("Custom")).getByText("This emails nobody yet.")).toBeTruthy();
    expect(within(ruleRow("High-intent alert")).queryByRole("button", { name: "Delete" })).toBeNull();
    expect(within(ruleRow("Custom")).getByRole("button", { name: "Delete" })).toBeTruthy();
  });

  it("pauses and tests one rule", async () => {
    show();
    const row = within(ruleRow("High-intent alert"));
    fireEvent.click(row.getByRole("switch", { name: "High-intent alert is on" }));
    await waitFor(() => expect(api.switchRule).toHaveBeenCalledWith("r1", { enabled: false }));
    fireEvent.click(row.getByRole("button", { name: "Test" }));
    await waitFor(() => expect(api.testRule).toHaveBeenCalledWith("r1"));
  });

  it("edits a rule, keeping its trigger when it's a starting rule", async () => {
    show();
    fireEvent.click(within(ruleRow("High-intent alert")).getByRole("button", { name: "Edit" }));
    const dialog = within(screen.getByRole("dialog"));
    expect((dialog.getByLabelText("What sets it off") as HTMLSelectElement).disabled).toBe(true);
    expect((dialog.getByLabelText(/Don't repeat within/) as HTMLInputElement).value).toBe("336");
    expect((dialog.getByLabelText(/Remind after/) as HTMLInputElement).value).toBe("48");
    fireEvent.change(dialog.getByLabelText("Name"), { target: { value: "Hot alert" } });
    fireEvent.click(dialog.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(api.saveRule).toHaveBeenCalledWith("r1", expect.objectContaining({ name: "Hot alert", chat_space_id: "s1", dedupe_hours: 336 })));
  });

  it("lets deal alerts be a dry run, and saves it going live", async () => {
    api.view = overview({
      rules: [rule({ id: "r9", key: "deal_alerts", name: "Deal alerts", event: "deal.alerts", enabled: true, exclusive: false, filters: { dry_run: true }, send_email: false, recipients: {}, tags: {}, chat_template: "{post}" })],
      events: [{ key: "deal.alerts", label: "Deal alerts", description: "Each morning.", tokens: ["post", "url"], scheduled: "daily" }],
    });
    show();
    fireEvent.click(within(ruleRow("Deal alerts")).getByRole("button", { name: "Edit" }));
    const dialog = within(screen.getByRole("dialog"));
    const dry = dialog.getByLabelText(/Dry run/) as HTMLInputElement;
    expect(dry.checked).toBe(true);
    fireEvent.click(dry);
    fireEvent.click(dialog.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(api.saveRule).toHaveBeenCalledWith("r9", expect.objectContaining({ filters: expect.objectContaining({ dry_run: false }) })));
  });

  it("lets a rule pick a chat space per side, defaulting to where each side posts today", async () => {
    api.view = overview({
      rules: [rule({ id: "r8", key: "deal_highlights", name: "Meeting highlights", event: "deal.highlights", chat_space_id: "s1", chat_template: "{highlights}", send_email: false, chat_space_by_workspace: {} })],
      events: [{ key: "deal.highlights", label: "Meeting highlights", description: "Booked.", tokens: ["highlights", "url"], scheduled: null, sides: true }],
      side_defaults: { partner: "s2", marketing: null },
    });
    show();
    fireEvent.click(within(ruleRow("Meeting highlights")).getByRole("button", { name: "Edit" }));
    const dialog = within(screen.getByRole("dialog"));
    const partner = dialog.getByLabelText("Chat space for Partnerships") as HTMLSelectElement;
    expect(partner.value).toBe("");
    expect(within(partner).getByText("Default: Demos tomorrow")).toBeTruthy();
    expect(dialog.getByLabelText("Chat space for Marketing")).toBeTruthy();
    fireEvent.change(partner, { target: { value: "s3" } });
    fireEvent.click(dialog.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(api.saveRule).toHaveBeenCalledWith("r8", expect.objectContaining({ chat_space_id: "s1", chat_space_by_workspace: { partner: "s3" } })));
  });

  it("shows a post the CRM writes as only where it goes", () => {
    api.view = overview({
      rules: [rule({ id: "r7", key: "partner_lead_received", name: "A partnership lead was received", event: "lead.partner_received", chat_space_id: "s1", chat_template: "", send_email: false })],
      events: [{ key: "lead.partner_received", label: "A partnership lead was received", description: "Assigned.", tokens: [], scheduled: null, built_in: true }],
    });
    show();
    fireEvent.click(within(ruleRow("A partnership lead was received")).getByRole("button", { name: "Edit" }));
    const dialog = within(screen.getByRole("dialog"));
    expect(dialog.queryByLabelText("Chat message")).toBeNull();
    expect(dialog.getByText(/The CRM writes this post itself/)).toBeTruthy();
    expect((dialog.getByRole("button", { name: "Save" }) as HTMLButtonElement).disabled).toBe(false);
  });

  it("shows the demos digest as only a time and a place", () => {
    show();
    fireEvent.click(within(ruleRow("Demos tomorrow digest")).getByRole("button", { name: "Edit" }));
    const dialog = within(screen.getByRole("dialog"));
    expect(dialog.queryByLabelText("Chat message")).toBeNull();
    expect(dialog.queryByRole("switch", { name: "Send email" })).toBeNull();
    expect((dialog.getByLabelText("At") as HTMLInputElement).value).toBe("18:00");
  });

  it("won't save a new rule until it can reach someone", async () => {
    show();
    fireEvent.click(screen.getByRole("button", { name: /Add rule/ }));
    const dialog = within(screen.getByRole("dialog"));
    const save = dialog.getByRole("button", { name: "Save" }) as HTMLButtonElement;
    expect(save.disabled).toBe(true);
    fireEvent.change(dialog.getByLabelText("Name"), { target: { value: "New" } });
    expect(dialog.getByText("Pick a chat space, email, or both")).toBeTruthy();
    fireEvent.click(dialog.getByRole("switch", { name: "Send email" }));
    expect(dialog.getByText("Write the email's subject and message")).toBeTruthy();
    fireEvent.change(dialog.getByLabelText("Email subject"), { target: { value: "Hi" } });
    fireEvent.change(dialog.getByLabelText(/Email message/), { target: { value: "Hello" } });
    fireEvent.change(dialog.getByLabelText("Who gets the email: other people"), { target: { value: "a@b.co, c@d.co" } });
    expect(save.disabled).toBe(false);
    fireEvent.click(save);
    await waitFor(() => expect(api.addRule).toHaveBeenCalledWith(expect.objectContaining({ name: "New", send_email: true, recipients: { emails: ["a@b.co", "c@d.co"] } })));
  });

  it("shows a send and opens what it said", () => {
    api.sends = [{ id: "x1", rule_id: "r1", rule_name: "High-intent alert", event: "intent.high_trigger", channel: "chat", space_name: "High Intent Leads", recipients: ["olu@beacon.li"], subject: null, body: "🔥 Acme", status: "skipped", error: "Not posted: outside production", is_test: true, created_at: "2026-10-30T10:00:00Z", sent_at: null }];
    show();
    const log = within(cardOf("Send log"));
    expect(log.getAllByText("Skipped").some((node) => node.tagName !== "OPTION")).toBe(true);
    expect(log.getByText("Test")).toBeTruthy();
    fireEvent.click(log.getByText("Not posted: outside production"));
    expect(log.getByText("🔥 Acme")).toBeTruthy();
  });

  it("reads only, for someone who can't change it", () => {
    api.view = overview({ can_edit: false });
    show(false);
    expect(screen.queryByRole("button", { name: /Add rule/ })).toBeNull();
    expect((screen.getByRole("switch", { name: "On" }) as HTMLButtonElement).disabled).toBe(true);
  });
});

describe("rule drafts", () => {
  it("says what's missing", () => {
    expect(ruleProblem(BLANK_RULE)).toMatch(/name/);
    expect(ruleProblem({ ...BLANK_RULE, name: "x" })).toMatch(/chat space/);
    expect(ruleProblem({ ...BLANK_RULE, name: "x", chat_space_id: "s" })).toMatch(/chat message/);
    expect(ruleProblem({ ...BLANK_RULE, name: "x", chat_space_id: "s", chat_template: "y" })).toBeNull();
    expect(ruleProblem({ ...BLANK_RULE, name: "x", event: "demos.digest", chat_space_id: "s" })).toBeNull();
  });

  it("keeps only what a rule saves", () => {
    expect(bodyOf(rule())).not.toHaveProperty("problem");
    expect(bodyOf(rule())).not.toHaveProperty("id");
    expect(bodyOf(null)).toBe(BLANK_RULE);
  });

  it("reads a list of emails however it's typed", () => {
    expect(parseEmailList(" a@b.co, c@d.co;e@f.co\ng@h.co ")).toEqual(["a@b.co", "c@d.co", "e@f.co", "g@h.co"]);
  });
});
