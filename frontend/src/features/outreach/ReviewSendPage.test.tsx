import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { CampaignStart, DraftCard, ReviewPage } from "@/shared/api/generated/model";
import { TooltipProvider } from "@/shared/ui";
import ReviewSendPage from "./ReviewSendPage";

const api = vi.hoisted(() => ({ tone: vi.fn(async () => ({ ran: true, flags: [], note: null })),
  data: null as unknown, manual: vi.fn(), retry: vi.fn(), open: vi.fn(), edit: vi.fn(), approve: vi.fn(), unapprove: vi.fn(), bulk: vi.fn(), regenerate: vi.fn(), skip: vi.fn(), discard: vi.fn(), markSent: vi.fn(), start: vi.fn(), dismiss: vi.fn(), finish: vi.fn(), setCall: vi.fn(), params: [] as unknown[],
}));
vi.mock("@/shared/api/generated/linkedin-send/linkedin-send", () => ({ useGetMyLinkedinSend: () => ({ data: undefined }) })); vi.mock("./LeadNudges", () => ({ LeadNudges: () => null })); // prettier-ignore
vi.mock("@tanstack/react-query", async (load) => ({ ...(await load<object>()), useQueryClient: () => ({ invalidateQueries: vi.fn() }) }));
vi.mock("@/features/tasks/TaskWork", () => ({ TaskWork: () => null })); vi.mock("./LinkedInSuggestions", () => ({ LinkedInSuggestions: () => null, useSuggestionCount: () => 0 })); // prettier-ignore
vi.mock("@/features/dealcycle/DealCycleTab", () => ({ DealCycleTab: () => <p>The deal cycle cards</p> }));
vi.mock("@/shared/api/generated/deal-cycle/deal-cycle", () => ({ useGetDealCycleCount: () => ({ data: { count: 2 } }) }));
vi.mock("@/features/tasks/useTaskWork", () => ({ useTaskWork: () => ({ setCall: api.setCall, setTouch: vi.fn() }) }));
vi.mock("@/shared/api/generated/team/team", () => ({ useListTeamMembers: () => ({ data: [{ id: "u2", name: "Bo Rep" }] }) }));
vi.mock("@/shared/api/generated/outreach/outreach", () => ({
  useGetReviewPage: (params: unknown) => {
    api.params.push(params);
    return { data: api.data, isLoading: false, error: null, refetch: vi.fn() };
  },
  getGetReviewPageQueryKey: () => ["review"],
  getGetReviewCountQueryKey: () => ["count"],
  openOutreachDraft: api.open, readOutreachDraftTone: api.tone,
  editOutreachDraft: api.edit,
  approveOutreachDraft: api.approve,
  unapproveOutreachDraft: api.unapprove,
  bulkApproveOutreachDrafts: api.bulk,
  regenerateOutreachDraft: api.regenerate,
  skipOutreachDraft: api.skip,
  discardOutreachDraft: api.discard,
  markOutreachDraftSent: api.markSent,
  sendOutreachDraftManually: api.manual,
  retryOutreachDraft: api.retry,
  startOutreachCampaign: api.start,
  dismissOutreachCampaign: api.dismiss,
  decideFinishedCampaign: api.finish,
}));

const card = (fields: Partial<DraftCard> = {}): DraftCard => ({
  id: "d1", enrollment_id: "e1", channel: "email", channel_label: "Email", step_index: 2, step_total: 10, goal: "Their pain, and one signal", sequence_name: "Beacon 19-day", status: "draft", thread: "new", subject: "Quick question", body: "Hello Dana", ps_line: "P.S. no thanks", edited: false, updated_with_signal: false, drafting: false, error: null, opened: false,
  due_at: "2026-10-31T15:00:00Z", approved_at: null, scheduled_for: null, sent_at: null, hold_reason: null, task_id: null, contact: { id: "c1", name: "Dana Lee", title: "VP Implementation", email: "dana@acme.com", email_sendable: true, phone: "+15550100", linkedin_url: "https://linkedin.com/in/dana", timezone: "America/Chicago", buying_role: "champion", why_this_person: "Runs implementation" },
  account: { id: "a1", name: "Acme", domain: "acme.com" }, ...fields,
}); // prettier-ignore

const page = (fields: Partial<ReviewPage> = {}): ReviewPage => ({ rep: { id: "u1", name: "Ada" }, can_choose_rep: false, reply_decisions: [], paused: [], starts: [], finished: [], replies: [], due_today: [], overdue: [], approved: [], upcoming: [], sent_today: [], waiting_for_room: 0, ...fields });

function show() {
  render(
    <MemoryRouter>
      <TooltipProvider>
        <ReviewSendPage />
      </TooltipProvider>
    </MemoryRouter>,
  );
}

const openCard = (name = /Dana Lee/) => fireEvent.click(screen.getByRole("button", { name }));

describe("Review & send", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    api.params = [];
    api.data = page({ due_today: [card()] });
    api.open.mockResolvedValue({ card: card(), signals: [{ detail: "New VP started" }], touches: [{ channel: "email", direction: "out", date: "2026-10-20T10:00:00Z", subject: "Hello" }], inputs: null });
    for (const fn of [api.edit, api.approve, api.unapprove, api.regenerate, api.skip, api.discard, api.markSent, api.dismiss, api.finish]) fn.mockResolvedValue(undefined);
    api.bulk.mockResolvedValue({ approved: 1, skipped: [] });
    api.start.mockResolvedValue({ enrolled: 2, queued: 0, skipped: [] });
  });

  it("says when nothing's waiting", () => {
    api.data = page();
    show();
    expect(screen.getByText("Nothing waiting")).toBeTruthy();
  });

  it("puts each card in its section, in order", () => {
    api.data = page({
      replies: [card({ id: "r", channel: "reply_email", contact: { ...card().contact, name: "Rae Reply" } })], due_today: [card()], overdue: [card({ id: "o", contact: { ...card().contact, name: "Ola Late" } })], upcoming: [card({ id: "u", contact: { ...card().contact, name: "Uma Next" } })], approved: [card({ id: "ap", status: "approved", contact: { ...card().contact, name: "Abe Approved" } })],
      sent_today: [card({ id: "s", status: "sent", sent_at: "2026-10-31T15:00:00Z", contact: { ...card().contact, name: "Sid Sent" } })],
    }); // prettier-ignore
    show();
    expect(screen.getAllByRole("heading", { level: 2 }).map((heading) => heading.textContent?.replace(/\d+/, "").trim())).toEqual(["Replies to answer", "Due today", "Overdue", expect.stringContaining("Approved"), "Upcoming", "Sent today"]);
  });

  it("opens a card with why, the signals and earlier touches, and records that it was opened", async () => {
    show();
    openCard();
    await waitFor(() => expect(api.open).toHaveBeenCalledWith("d1"));
    expect(await screen.findByText("New VP started")).toBeTruthy();
    expect(screen.getByText("Runs implementation")).toBeTruthy();
    expect(screen.getByText("P.S. no thanks")).toBeTruthy();
    expect((screen.getByLabelText("Subject") as HTMLInputElement).value).toBe("Quick question");
    expect((screen.getByLabelText("Message") as HTMLTextAreaElement).value).toBe("Hello Dana");
  });

  it("saves an edit before approving, and moves to the next card", async () => {
    api.data = page({ due_today: [card(), card({ id: "d2", contact: { ...card().contact, name: "Sam Fox" } })] });
    show();
    openCard();
    fireEvent.change(screen.getByLabelText("Message"), { target: { value: "My words" } });
    fireEvent.click(screen.getByRole("button", { name: /Approve & next/ }));
    await waitFor(() => expect(api.approve).toHaveBeenCalledWith("d1"));
    expect(api.edit).toHaveBeenCalledWith("d1", { subject: "Quick question", body: "My words" });
    await waitFor(() => expect(api.open).toHaveBeenCalledWith("d2"));
  });

  it("approves with the A key, but not while typing", async () => {
    show();
    openCard();
    fireEvent.keyDown(screen.getByLabelText("Message"), { key: "a" });
    expect(api.approve).not.toHaveBeenCalled();
    fireEvent.keyDown(window, { key: "a" });
    await waitFor(() => expect(api.approve).toHaveBeenCalledWith("d1"));
  });

  it("can't approve an empty email, but can an empty connection note", () => {
    api.data = page({ due_today: [card({ body: null })] });
    const { unmount } = render(<MemoryRouter><TooltipProvider><ReviewSendPage /></TooltipProvider></MemoryRouter>); // prettier-ignore
    openCard();
    expect((screen.getByRole("button", { name: /Approve & next/ }) as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getByText(/No draft yet\. Studio writes it/)).toBeTruthy();
    unmount();
    api.data = page({ due_today: [card({ channel: "linkedin_connect", channel_label: "LinkedIn connect", thread: null, body: "", ps_line: null })] });
    show();
    openCard();
    expect((screen.getByRole("button", { name: /Approve & next/ }) as HTMLButtonElement).disabled).toBe(false);
    expect(screen.getByLabelText("Connection note (0/200)")).toBeTruthy();
  });

  it("rewrites with an instruction", async () => {
    show();
    openCard();
    fireEvent.click(screen.getByRole("button", { name: /Regenerate/ }));
    fireEvent.change(await screen.findByLabelText(/What should change/), { target: { value: "shorter" } });
    fireEvent.click(screen.getByRole("button", { name: "Rewrite it" }));
    await waitFor(() => expect(api.regenerate).toHaveBeenCalledWith("d1", { instruction: "shorter" }));
  });

  it("has no Skip or Discard: Pause campaign, Pause account and Mark not fit instead (4 Nov 2026)", () => {
    show();
    openCard();
    expect(screen.queryByRole("button", { name: /Skip|Discard/ })).toBeNull();
    expect(screen.getByRole("button", { name: /Pause campaign/ })).toBeTruthy();
    expect(screen.getByRole("button", { name: /Pause account/ })).toBeTruthy();
    expect(screen.getByRole("button", { name: /Mark not fit/ })).toBeTruthy();
  });

  it("only lets opened cards be ticked, and approves them together", async () => {
    api.data = page({ due_today: [card({ opened: true }), card({ id: "d2", contact: { ...card().contact, name: "Sam Fox" } })] });
    show();
    expect((screen.getByRole("checkbox", { name: "Select Sam Fox" }) as HTMLInputElement).disabled).toBe(true);
    fireEvent.click(screen.getByRole("checkbox", { name: "Select Dana Lee" }));
    fireEvent.click(within(screen.getByRole("toolbar", { name: "Bulk actions" })).getByRole("button", { name: "Approve" }));
    await waitFor(() => expect(api.bulk).toHaveBeenCalledWith({ ids: ["d1"] }));
  });

  it("keeps a selection to one step type", () => {
    api.data = page({ due_today: [card({ opened: true }), card({ id: "d2", opened: true, channel: "linkedin_message", channel_label: "LinkedIn message", contact: { ...card().contact, name: "Sam Fox" } })] });
    show();
    fireEvent.click(screen.getByRole("checkbox", { name: "Select Dana Lee" }));
    fireEvent.click(screen.getByRole("checkbox", { name: "Select Sam Fox" }));
    expect((screen.getByRole("checkbox", { name: "Select Dana Lee" }) as HTMLInputElement).checked).toBe(false);
    expect((screen.getByRole("checkbox", { name: "Select Sam Fox" }) as HTMLInputElement).checked).toBe(true);
  });

  it("opens the call screen with the step's task for a call card", () => {
    api.data = page({ due_today: [card({ channel: "call_task", channel_label: "Call", body: null, thread: null, ps_line: null, task_id: "t1" })] });
    show();
    openCard();
    expect(screen.queryByRole("button", { name: /Approve/ })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Call" }));
    expect(api.setCall).toHaveBeenCalledWith({ prospectId: "c1", phone: "+15550100", cadenceTaskId: "t1", dialOnOpen: true });
  });

  it("offers Open link and Mark sent for an approved LinkedIn step, and cancel for either", async () => {
    api.data = page({ approved: [card({ channel: "linkedin_message", channel_label: "LinkedIn message", thread: null, status: "approved", ps_line: null })] });
    show();
    openCard();
    expect(screen.getByRole("button", { name: /Open link/ })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    await waitFor(() => expect(api.unapprove).toHaveBeenCalledWith("d1"));
    fireEvent.click(screen.getByRole("button", { name: "Mark sent" }));
    await waitFor(() => expect(api.markSent).toHaveBeenCalledWith("d1", {}));
  });

  it("says when an approved email goes, and from where", () => {
    api.data = page({ approved: [card({ status: "scheduled", scheduled_for: "2026-11-02T15:00:00Z", inbox_email: "ada@trybeacon.co" })] });
    show();
    openCard();
    expect(screen.getByText(/Goes out at .* \(your time\) from ada@trybeacon\.co/)).toBeTruthy();
    expect(screen.getByRole("button", { name: "Cancel" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Mark sent" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Send manually" })).toBeNull();
  });

  it("says why an approved email is waiting", () => {
    api.data = page({ approved: [card({ status: "approved", send_note: "No outreach inbox can send yet." })] });
    show();
    openCard();
    expect(screen.getByText(/No outreach inbox can send yet/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Send manually" })).toBeNull();
  });

  it("when the inboxes are full, warns before opening Gmail", async () => {
    const tab = { opener: {}, location: { href: "" }, close: vi.fn() };
    const open = vi.spyOn(window, "open").mockReturnValue(tab as unknown as Window);
    api.manual.mockResolvedValue({ url: "https://mail.google.com/mail/u/ada/?view=cm", inbox_email: "ada@trybeacon.co" });
    api.data = page({ approved: [card({ status: "approved", capacity_wait: true, send_note: "Today's limit on this inbox is used up.", scheduled_for: "2026-11-04T15:05:00Z" })] });
    show();
    openCard();
    fireEvent.click(screen.getByRole("button", { name: "Send manually" }));
    expect(api.manual).not.toHaveBeenCalled();
    expect(within(screen.getByRole("dialog")).getByText(/counts against its reputation/)).toBeTruthy();
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Open Gmail" }));
    await waitFor(() => expect(api.manual).toHaveBeenCalledWith("d1"));
    await waitFor(() => expect(tab.location.href).toContain("mail.google.com"));
    open.mockRestore();
  });

  it("shows why a step is held, and offers only Pause", () => {
    api.data = page({ due_today: [card({ status: "held", hold_reason: "Their email bounced. Prospecting is looking for a new one." })] });
    show();
    openCard();
    expect(screen.getByText(/Their email bounced/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: /Skip/ })).toBeNull();
    expect(screen.queryByRole("button", { name: /Mark not fit/ })).toBeNull();
    expect(screen.getByRole("button", { name: /Pause campaign/ })).toBeTruthy();
    expect(screen.queryByRole("button", { name: /Approve/ })).toBeNull();
  });

  it("offers Retry after a failed send", async () => {
    api.data = page({ needs_you: [card({ status: "failed", error: "Gmail said no.", delivery_state: "needs_you", delivery_reason: "Gmail didn't accept it." })] });
    show();
    openCard();
    expect(await screen.findByRole("button", { name: /Retry/ })).toBeTruthy();
    expect(screen.getAllByText(/Gmail didn't accept it/).length).toBeGreaterThan(0);
  });

  it("marks a bounced email in what went today", () => {
    api.data = page({ sent_today: [card({ status: "failed", sent_at: "2026-10-31T15:00:00Z", bounced: true })] });
    show();
    expect(screen.getByText("Bounced")).toBeTruthy();
  });

  it("says when none of a rep's inboxes can send", () => {
    api.data = page({ inbox_note: "None of these inboxes can send today." });
    show();
    expect(screen.getByText(/None of these inboxes/)).toBeTruthy();
    expect(screen.getByRole("link", { name: "Open it" }).getAttribute("href")).toBe("/settings/inboxes");
  });

  it("shows upcoming steps read-only", () => {
    api.data = page({ upcoming: [card()] });
    show();
    openCard();
    expect((screen.getByLabelText("Message") as HTMLTextAreaElement).readOnly).toBe(true);
    expect(screen.queryByRole("button", { name: /Approve/ })).toBeNull();
    expect(screen.queryByRole("button", { name: /Skip step/ })).toBeNull();
  });

  it("says what's going on with a draft", () => {
    api.data = page({ due_today: [card({ drafting: true, updated_with_signal: true, step_index: null, error: "Studio didn't write this one." })] });
    show();
    expect(screen.getByText("Being written")).toBeTruthy();
    expect(screen.getByText("Updated with new signal")).toBeTruthy();
    expect(screen.getByText("Signal touch")).toBeTruthy();
    openCard();
    expect(screen.getByText("Studio didn't write this one.")).toBeTruthy();
  });

  it("doesn't call an answer to a reply a signal touch", () => {
    api.data = page({ replies: [card({ channel: "reply_email", channel_label: "Email reply", step_index: null, thread: "reply" })] });
    show();
    expect(screen.queryByText("Signal touch")).toBeNull();
  });

  const start: CampaignStart = {
    task_id: "t1", company_id: "a1", company_name: "Acme", template: { id: "s1", name: "Beacon 19-day" }, templates: [{ id: "s1", name: "Beacon 19-day" }, { id: "s2", name: "Other" }],
    contacts: [{ id: "c1", name: "Bea Buyer", title: "CFO", buying_role: "economic_buyer", ticked: true, ok: true, reason: null, note: null }, { id: "c2", name: "Sam Signer", title: "COO", buying_role: "signer", ticked: false, ok: true, reason: null, note: "No A or B email, so the email steps are skipped." }, { id: "c3", name: "Do Not", title: null, buying_role: null, ticked: false, ok: false, reason: "Marked do not contact.", note: null }],
  }; // prettier-ignore

  it("starts a campaign with who's ticked, and shows why someone can't join", async () => {
    api.data = page({ starts: [start] });
    show();
    expect(screen.getByText("Marked do not contact.")).toBeTruthy();
    expect(screen.getByText(/email steps are skipped/)).toBeTruthy();
    const boxes = screen.getAllByRole("checkbox") as HTMLInputElement[];
    expect(boxes.map((box) => [box.checked, box.disabled])).toEqual([[true, false], [false, false], [false, true]]);
    fireEvent.click(boxes[1]);
    fireEvent.change(screen.getByLabelText("Template"), { target: { value: "s2" } });
    fireEvent.click(screen.getByRole("button", { name: "Start campaign" }));
    await waitFor(() => expect(api.start).toHaveBeenCalledWith("t1", { contact_ids: ["c1", "c2"], sequence_id: "s2" }));
    fireEvent.click(screen.getByRole("button", { name: "Not now" }));
    await waitFor(() => expect(api.dismiss).toHaveBeenCalledWith("t1"));
  });

  it("can't start with nobody ticked", () => {
    api.data = page({ starts: [{ ...start, contacts: [] }] });
    show();
    expect((screen.getByRole("button", { name: "Start campaign" }) as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getByText(/No ready contacts yet/)).toBeTruthy();
  });

  it("asks what to do with a finished campaign", async () => {
    api.data = page({ finished: [{ task_id: "t2", contact_id: "c1", contact_name: "Dana Lee", company_name: "Acme" }] });
    show();
    fireEvent.click(screen.getByRole("button", { name: "Nurture" }));
    await waitFor(() => expect(api.finish).toHaveBeenCalledWith("t2", { choice: "nurture" }));
    fireEvent.click(screen.getByRole("button", { name: "Close" }));
    await waitFor(() => expect(api.finish).toHaveBeenCalledWith("t2", { choice: "close" }));
  });

  it("says how many are waiting for room, and lets an admin look at someone else's", () => {
    api.data = page({ due_today: [card()], can_choose_rep: true, waiting_for_room: 3 });
    show();
    expect(screen.getByText(/3 waiting for room/)).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Whose steps"), { target: { value: "u2" } });
    expect(api.params[api.params.length - 1]).toMatchObject({ rep_id: "u2" });
  });
});

describe("the two tabs", () => {
  it("shows campaign drafts first, and the deal cycle on its own tab with its count", () => {
    api.data = page({ due_today: [card()] });
    show();
    expect(screen.getByRole("radio", { name: "Deal cycle (2)" })).toBeInTheDocument();
    expect(screen.queryByText("The deal cycle cards")).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("radio", { name: "Deal cycle (2)" }));
    expect(screen.getByText("The deal cycle cards")).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Due today" })).not.toBeInTheDocument();
  });
});
