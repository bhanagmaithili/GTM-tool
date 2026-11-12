import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { TooltipProvider } from "@/shared/ui";
import type { CycleCard, DealCycleView } from "@/shared/api/generated/model";
import DayReviewPage from "./DayReviewPage";
import { DealCycleCard } from "./DealCycleCard";
import { DealCyclePanel } from "./DealCyclePanel";
import { NotesDialog } from "./NotesDialog";

const api = vi.hoisted(() => ({
  view: null as unknown, mine: null as unknown, review: null as unknown, approve: vi.fn(() => Promise.resolve()), skip: vi.fn(() => Promise.resolve()), edit: vi.fn(() => Promise.resolve()), regenerate: vi.fn(() => Promise.resolve()), pricing: vi.fn(() => Promise.resolve()),
  docApprove: vi.fn(() => Promise.resolve()), docSkip: vi.fn(() => Promise.resolve()), notes: vi.fn(() => Promise.resolve()), noShow: vi.fn(() => Promise.resolve()), refresh: vi.fn(() => Promise.resolve()), decide: vi.fn(() => Promise.resolve()), update: vi.fn(() => Promise.resolve()), commitment: vi.fn(() => Promise.resolve()), loss: vi.fn(() => Promise.resolve()), ask: vi.fn(() => Promise.resolve()), reopen: vi.fn(() => Promise.resolve()), upload: vi.fn(() => Promise.resolve({ audio_id: "a1" })),
})); // prettier-ignore

vi.mock("@/shared/api/generated/prospects/prospects", () => ({ useGetTheirTimes: () => ({ data: [{ email: "ana@initech.example", prospect_id: "p1", name: "Ana Lee", timezone: "America/New_York" }] }) }));
vi.mock("@/shared/api/generated/deals/deals", () => ({ useListDealDocuments: () => ({ data: [{ id: "d9", filename: "Pilot plan.pdf", drive_link: null, opens_from_gmail: false, sources: [] }], isLoading: false }) }));
vi.mock("@/shared/api/generated/linkedin-send/linkedin-send", () => ({ useGetMyLinkedinSend: () => ({ data: undefined }) }));
vi.mock("@tanstack/react-query", async (load) => ({ ...(await load<object>()), useQueryClient: () => ({ invalidateQueries: vi.fn() }) }));
vi.mock("@/shared/api/legacy", () => ({ uploadStageNoteAudio: api.upload }));
vi.mock("@/shared/session/me", async (load) => ({ ...(await load<object>()), useMe: () => ({ data: undefined }) }));
vi.mock("@/shared/api/generated/deal-cycle/deal-cycle", () => ({
  useGetDealDraftRecipients: () => ({ data: { options: [], attendees: [] }, isError: false }), approveDealDraft: api.approve, skipDealDraft: api.skip, editDealDraft: api.edit, regenerateDealDraft: api.regenerate, approveDealDraftPricing: api.pricing, approveDealDocument: api.docApprove, skipDealDocument: api.docSkip, approveDealDocumentPricing: api.pricing, regenerateDealDocument: api.regenerate,
  addMeetingNotes: api.notes, markMeetingNoShow: api.noShow, refreshDealCycle: api.refresh, decideDealQualified: api.decide, decideDealUpdate: api.update, changeDealCommitment: api.commitment, confirmDealLossReview: api.loss, askDealUpdate: api.ask, reopenDealDraft: api.reopen,
  useGetDealCycle: () => ({ data: api.view, isLoading: false, error: null }), getGetDealCycleQueryKey: () => ["cycle"], useGetMyDealCycle: () => ({ data: api.mine }), getGetMyDealCycleQueryKey: () => ["mine"], useGetDealMomentum: () => ({ data: [] }),
  useGetDayReview: () => ({ data: api.review, isLoading: false, error: null }), getGetDayReviewQueryKey: () => ["review"],
})); // prettier-ignore

const show = (node: React.ReactNode) =>
  render(
    <MemoryRouter>
      <TooltipProvider>{node}</TooltipProvider>
    </MemoryRouter>,
  );

const card = (fields: Partial<CycleCard> = {}): CycleCard => ({
  id: "c1", type: "email", deal_id: "d1", deal_name: "Acme - Beacon", stage: "demo_done", stage_label: "Demo done", account: "Acme", account_id: "a1", why: "After meeting: what's next", prompt_key: "deal.mom", prompt_title: "Follow-up or minutes", prompt_version: 3, status: "draft",
  sender: { id: "u1", name: "Ada" }, to: ["dana@acme.example"], cc: [], subject: "Today", body: "Thanks Dana.", edited: false, attachments: [{ name: "Deck", url: "https://x.example/deck", reason: "They asked" }], ae_checklist: ["Check the date"], flags: ["A link was replaced"], invite: null, url: null, error: null, rewriting: false,
  pricing_required: false, pricing_approved: false, can_approve_pricing: false, can_act: true, created_at: "2026-11-03T16:00:00Z", ...fields,
}); // prettier-ignore

const view = (fields: Partial<DealCycleView> = {}): DealCycleView =>
  ({
    deal_id: "d1", watch_flags: ["No next meeting booked"], note: { stands: "Quiet", next_action: "Call Dana" }, note_at: "2026-11-03T16:00:00Z", brief: "## Snapshot", highlights: "VP joining", attendees: [{ name: "Pat Kim", title: "CFO", why: "Holds the budget" }], brief_at: "2026-11-03T16:00:00Z", assessment: { learned: "40 people", meddpicc: { metrics: { score: 2, evidence: "Weeks lost", gap: "How many" } } }, assessed_at: "2026-11-03T16:00:00Z",
    suggested_updates: [{ id: "u1", field: "next_step", value: "Send ROI", reason: "They asked", status: "open" }], prep: { objective: "Agree a pilot" }, answers: [], alerts: [{ text: "A competitor came up" }], commitments: [{ id: "k1", owner_side: "beacon", owner: "Ada", text: "Send the ROI", due_at: "2026-11-01T00:00:00Z", status: "open", overdue: true, source: null }],
    meetings: [{ meeting_id: "m1", title: "Acme call", scheduled_at: "2026-11-03T17:00:00Z", notes_state: "missing", notes_source: null, notes_url: null, can_add_notes: true }], qualified_status: "pending", qualified_due_at: "2030-01-01T00:00:00Z", qualified_reason: null, loss_review: null, loss_review_confirmed_at: null, open_cards: 2, refreshing: false, can_refresh: true, studio_ready: true, ...fields,
  }) as DealCycleView; // prettier-ignore

beforeEach(() => {
  for (const mock of [api.approve, api.skip, api.edit, api.regenerate, api.pricing, api.docApprove, api.docSkip, api.notes, api.noShow, api.refresh, api.decide, api.update, api.commitment, api.loss, api.ask]) mock.mockClear();
});

describe("a draft an email from the rep's mailbox did", () => {
  it("names the email, links it on the deal, and reopens in one click", async () => {
    const onChanged = vi.fn();
    show(<DealCycleCard card={card({ status: "sent_gmail", cleared_by: { activity_id: "a9", subject: "Re: pricing", at: "2026-11-04T09:00:00Z" } })} onChanged={onChanged} />);
    expect(screen.getByText("Sent from Gmail")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Re: pricing/ })).toHaveAttribute("href", "/deals/d1?tab=emails");
    fireEvent.click(screen.getByRole("button", { name: /reopen/i }));
    await waitFor(() => expect(api.reopen).toHaveBeenCalledWith("c1"));
  });
});

describe("a card that cleared itself on the rep's activity", () => {
  it("says why and reopens in one click", async () => {
    const onChanged = vi.fn();
    show(<DealCycleCard card={card({ status: "resolved", resolved_note: "Ada emailed Dana on 6 Nov" })} onChanged={onChanged} />);
    expect(screen.getByText("Cleared")).toBeInTheDocument();
    expect(screen.getByText(/Cleared: Ada emailed Dana on 6 Nov/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /reopen/i }));
    await waitFor(() => expect(api.reopen).toHaveBeenCalledWith("c1"));
  });
});

describe("a card on the Deal cycle tab", () => {
  it("shows the deal, why it exists, the draft, attachments with reasons, and what to check", () => {
    show(<DealCycleCard card={card()} onChanged={vi.fn()} />);
    expect(screen.getByRole("link", { name: "Acme - Beacon" })).toHaveAttribute("href", "/deals/d1");
    expect(screen.getByText(/Why this exists: After meeting/)).toBeInTheDocument();
    expect(screen.getByText(/prompt version 3/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Deck" })).toHaveAttribute("href", "https://x.example/deck");
    expect(screen.getByText(/They asked/)).toBeInTheDocument();
    expect(screen.getByText("Check the date")).toBeInTheDocument();
    expect(screen.getByText("A link was replaced")).toBeInTheDocument();
    expect(screen.getByText(/From Ada's own inbox to dana@acme.example/)).toBeInTheDocument();
  });

  it("shows it goes from their own email at the top, and holds Approve until what stops it is fixed", () => {
    show(<DealCycleCard card={card({ sending_from: { kind: "own", email: "ada@beacon.li" }, message_check: { stops: ["It still has a placeholder in it: {{date}}. Fill that in first."], flags: [], fixes: [], fixed_text: null } })} onChanged={vi.fn()} />);
    expect(screen.getByText("Sending from")).toBeInTheDocument();
    expect(screen.getByText("ada@beacon.li")).toBeInTheDocument();
    expect(screen.getByText("Own email")).toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveTextContent("placeholder");
    expect(screen.getByRole("button", { name: "Approve and send" })).toBeDisabled();
  });

  it("shows a draft's links on their words, and only web addresses become links", () => {
    show(<DealCycleCard card={card({ body: "Here's our [explainer video](https://x.example/v) and [bad](javascript:alert(1))." })} onChanged={vi.fn()} />);
    expect(screen.getByRole("link", { name: "explainer video" })).toHaveAttribute("href", "https://x.example/v");
    expect(screen.queryByRole("link", { name: "bad" })).not.toBeInTheDocument();
    expect(screen.getByText(/\[bad\]\(javascript:alert\(1\)\)/)).toBeInTheDocument();
  });

  it("shows a draft's bold as bold, without the stars", () => {
    show(<DealCycleCard card={card({ body: "**1)** Team size\n**a)** under 20" })} onChanged={vi.fn()} />);
    expect(screen.getByText("1)").tagName).toBe("STRONG");
    expect(screen.getByText("a)").tagName).toBe("STRONG");
    expect(screen.queryByText(/\*\*/)).not.toBeInTheDocument();
  });

  it("approves and edits, with Clear in the box and no Skip", async () => {
    const changed = vi.fn();
    show(<DealCycleCard card={card()} onChanged={changed} />);
    fireEvent.click(screen.getByRole("button", { name: "Approve and send" }));
    await waitFor(() => expect(api.approve).toHaveBeenCalledWith("c1"));
    await waitFor(() => expect(changed).toHaveBeenCalled());
    expect(screen.queryByRole("button", { name: "Skip" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Edit" }));
    fireEvent.click(screen.getByRole("button", { name: /Clear/ }));
    fireEvent.change(screen.getByLabelText("Message"), { target: { value: "New words" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(api.edit).toHaveBeenCalledWith("c1", { subject: "Today", body: "New words" }));
  });

  it("lets the rep take an attachment off and add one from the deal's files, and Save sends the list as shown", async () => {
    api.edit.mockClear();
    show(<DealCycleCard card={card()} onChanged={vi.fn()} />);
    fireEvent.click(screen.getByRole("button", { name: "Edit" }));
    fireEvent.click(screen.getByRole("button", { name: "Remove Deck" }));
    expect(screen.getByText("Nothing attached.")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "From the deal's files" }));
    fireEvent.click(await screen.findByRole("button", { name: "Pilot plan.pdf" }));
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(api.edit).toHaveBeenCalledWith("c1", { subject: "Today", body: "Thanks Dana.", attachments: [{ name: "Pilot plan.pdf", url: "", reason: "Added by you", document_id: "d9" }] }));
  });

  it("lets the rep change who the email goes to, and Save sends To and Copy only when they changed", async () => {
    api.edit.mockClear();
    show(<DealCycleCard card={card({ to: ["dana@acme.example"], cc: [] })} onChanged={vi.fn()} />);
    fireEvent.click(screen.getByRole("button", { name: "Edit" }));
    fireEvent.change(screen.getByLabelText("Add an address to Copy"), { target: { value: "boss@acme.example" } });
    fireEvent.keyDown(screen.getByLabelText("Add an address to Copy"), { key: "Enter" });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(api.edit).toHaveBeenCalledWith("c1", expect.objectContaining({ to: ["dana@acme.example"], cc: ["boss@acme.example"] })));
  });

  it("can't be sent while pricing is waiting, and an approver can clear it", async () => {
    show(<DealCycleCard card={card({ pricing_required: true, status: "needs_pricing", can_approve_pricing: true, pricing_first_approved: true, pricing_waiting_on: "Rakesh" })} onChanged={vi.fn()} />);
    expect(screen.getByText("Pricing: waiting on Rakesh")).toBeInTheDocument();
    expect(screen.getByText("This has had its first approval. Yours is the final one.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Approve and send" })).toBeDisabled();
    fireEvent.click(screen.getByRole("button", { name: "Approve pricing" }));
    await waitFor(() => expect(api.pricing).toHaveBeenCalledWith("c1"));
  });

  it("opens a document in Google, says edited, and approves", async () => {
    show(<DealCycleCard card={card({ type: "roi_model", subject: "Acme × Beacon | ROI model (draft)", url: "https://docs.google.com/spreadsheets/d/x", edited: true, sender: null, to: [], attachments: [], flags: [], ae_checklist: [] })} onChanged={vi.fn()} />);
    expect(screen.getByRole("link", { name: "Open in Google" })).toHaveAttribute("href", "https://docs.google.com/spreadsheets/d/x");
    expect(screen.getByText("Edited")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Edit" })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Approve" }));
    await waitFor(() => expect(api.docApprove).toHaveBeenCalledWith("c1"));
  });

  it("offers no actions to someone who can't act, or once it's gone", () => {
    const { unmount } = show(<DealCycleCard card={card({ can_act: false })} onChanged={vi.fn()} />);
    expect(screen.queryByRole("button", { name: "Approve and send" })).not.toBeInTheDocument();
    unmount();
    show(<DealCycleCard card={card({ status: "sent" })} onChanged={vi.fn()} />);
    expect(screen.queryByRole("button", { name: "Skip" })).not.toBeInTheDocument();
    expect(screen.getByText("Sent")).toBeInTheDocument();
  });
});

describe("the deal page's tab", () => {
  it("shows the note, flags, suggestions, commitments, brief and assessment", async () => {
    api.view = view();
    show(<DealCyclePanel dealId="d1" />);
    expect(await screen.findByText("Pat Kim, CFO: Holds the budget")).toBeInTheDocument();
    expect(screen.getByText("Quiet").tagName).toBe("LI");
    expect(screen.getByText("Call Dana")).toBeInTheDocument();
    expect(screen.getByText("No next meeting booked")).toBeInTheDocument();
    expect(screen.queryByRole("img", { name: /stalled|slowing/i })).not.toBeInTheDocument();
    expect(screen.getByText("VP joining")).toBeInTheDocument();
    expect(screen.getByText("A competitor came up")).toBeInTheDocument();
    expect(screen.getByText("Weeks lost")).toBeInTheDocument();
    expect(screen.getByText("Overdue")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Accept" }));
    await waitFor(() => expect(api.update).toHaveBeenCalledWith("d1", "u1", "accept"));
    fireEvent.click(screen.getByRole("button", { name: "Done" }));
    await waitFor(() => expect(api.commitment).toHaveBeenCalledWith("k1", { status: "done" }));
    fireEvent.click(screen.getByRole("button", { name: "Refresh deal" }));
    await waitFor(() => expect(api.refresh).toHaveBeenCalledWith("d1"));
  });

  it("asks qualified or not, and not qualified needs a reason", async () => {
    api.view = view();
    show(<DealCyclePanel dealId="d1" />);
    fireEvent.click(screen.getByRole("button", { name: "Not qualified" }));
    const confirm = screen.getByRole("button", { name: "Mark not qualified" });
    expect(confirm).toBeDisabled();
    fireEvent.change(screen.getByLabelText("Why isn't it qualified?"), { target: { value: "No budget this year" } });
    fireEvent.change(screen.getByLabelText(/Where it goes/), { target: { value: "cold" } });
    fireEvent.click(confirm);
    await waitFor(() => expect(api.decide).toHaveBeenCalledWith("d1", { qualified: false, reason: "No budget this year", stage: "cold" }));
  });

  it("shows only the last run's flags, with the earlier ones folded away", async () => {
    api.view = view({ alerts: [{ text: "New flag", at: "2026-11-02T00:39:00" }, { text: "Also new", at: "2026-11-02T00:39:00" }, { text: "Old flag", at: "2026-11-01T00:39:00" }, { text: "From before stamps" }] });
    show(<DealCyclePanel dealId="d1" />);
    expect(await screen.findByText("New flag")).toBeInTheDocument();
    const earlier = screen.getByText("Earlier flags (2)").closest("details") as HTMLElement;
    expect(earlier).not.toHaveAttribute("open");
    expect(within(earlier).getByText("Old flag")).toBeInTheDocument();
    expect(within(earlier).getByText("From before stamps")).toBeInTheDocument();
    expect(within(earlier).queryByText("New flag")).not.toBeInTheDocument();
    expect(within(earlier).queryByText("Also new")).not.toBeInTheDocument();
  });

  it("keeps flags from before runs were stamped as current, with nothing to unfold", async () => {
    api.view = view({ alerts: [{ text: "One" }, { text: "Two" }] });
    show(<DealCyclePanel dealId="d1" />);
    expect(await screen.findByText("One")).toBeInTheDocument();
    expect(screen.getByText("Two")).toBeInTheDocument();
    expect(screen.queryByText(/Earlier flags/)).not.toBeInTheDocument();
  });

  it("confirms a loss review", async () => {
    api.view = view({ qualified_status: null, loss_review: "They chose a cheaper tool" });
    show(<DealCyclePanel dealId="d1" />);
    fireEvent.click(screen.getByRole("button", { name: "Edit" }));
    fireEvent.change(screen.getByLabelText("Loss review"), { target: { value: "They chose a cheaper tool in Q4" } });
    fireEvent.click(screen.getByRole("button", { name: "Confirm" }));
    await waitFor(() => expect(api.loss).toHaveBeenCalledWith("d1", { text: "They chose a cheaper tool in Q4" }));
  });

  it("shows a loss review as text to read, with its labels and bullets, and can confirm it unchanged", async () => {
    const review = "Why we lost (timing): No budget this year.\n\nEvidence:\n- Budget frozen (Stage note, 2026-11-01)\n- No meeting held\n\nNurture: no";
    api.view = view({ qualified_status: null, loss_review: review });
    show(<DealCyclePanel dealId="d1" />);
    expect(screen.queryByLabelText("Loss review")).not.toBeInTheDocument();
    expect(screen.getByText("Why we lost (timing):")).toHaveClass("font-medium");
    expect(screen.getByText("Budget frozen (Stage note, 2026-11-01)").tagName).toBe("LI");
    expect(screen.getByText("No meeting held").tagName).toBe("LI");
    fireEvent.click(screen.getByRole("button", { name: "Confirm" }));
    await waitFor(() => expect(api.loss).toHaveBeenCalledWith("d1", { text: review }));
  });

  it("drops an edit to a loss review on cancel, and shows a rep's own wording as they wrote it", () => {
    api.view = view({ qualified_status: null, loss_review: "They chose a cheaper tool" });
    show(<DealCyclePanel dealId="d1" />);
    fireEvent.click(screen.getByRole("button", { name: "Edit" }));
    fireEvent.change(screen.getByLabelText("Loss review"), { target: { value: "Changed my mind" } });
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(screen.getByText("They chose a cheaper tool")).toBeInTheDocument();
    expect(screen.queryByText("Changed my mind")).not.toBeInTheDocument();
  });

  it("shows a confirmed loss review the same way, with nothing to press", () => {
    api.view = view({ qualified_status: null, loss_review: "Evidence:\n- No meeting held", loss_review_confirmed_at: "2026-11-01T00:00:00Z" });
    show(<DealCyclePanel dealId="d1" />);
    expect(screen.getByText("No meeting held").tagName).toBe("LI");
    expect(screen.queryByRole("button", { name: "Confirm" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Edit" })).not.toBeInTheDocument();
  });

  it("says when there's no webhook, rather than a button that does nothing", () => {
    api.view = view({ studio_ready: false, suggested_updates: [], qualified_status: null });
    show(<DealCyclePanel dealId="d1" />);
    expect(screen.getByRole("button", { name: "Refresh deal" })).toBeDisabled();
    expect(screen.getByText(/deal_cycle slot has no webhook/)).toBeInTheDocument();
  });
});

describe("missing notes", () => {
  it("pastes, needs more than a word, and can say it didn't happen", async () => {
    const onDone = vi.fn();
    show(<NotesDialog meetingId="m1" title="Acme call" onClose={vi.fn()} onDone={onDone} />);
    expect(screen.getByRole("dialog", { name: "No transcript found for Acme call" })).toBeInTheDocument();
    const save = screen.getByRole("button", { name: "Save" });
    expect(save).toBeDisabled();
    fireEvent.change(screen.getByLabelText("What happened, and what's next?"), { target: { value: "It went well, they want the ROI." } });
    fireEvent.click(save);
    await waitFor(() => expect(api.notes).toHaveBeenCalledWith("m1", { text: "It went well, they want the ROI." }));
    await waitFor(() => expect(onDone).toHaveBeenCalled());
  });

  it("marks a no-show", async () => {
    show(<NotesDialog meetingId="m1" title="Acme call" onClose={vi.fn()} onDone={vi.fn()} />);
    fireEvent.click(screen.getByRole("button", { name: "It didn't happen" }));
    await waitFor(() => expect(api.noShow).toHaveBeenCalledWith("m1"));
  });
});

describe("the day review", () => {
  it("lists everything that needs a push, and asks the AE for an update", async () => {
    api.review = {
      deals: [{ deal_id: "d1", deal_name: "Acme", stage_label: "Demo done", owner: { id: "u1", name: "Ada" }, engagement: { state: "gone_quiet", label: "Gone quiet", reason: "Nothing from either side in 3 weeks", last_rep: null, last_client: null, since_reply: 0, last_touch_at: null, next_meeting: null }, flags: ["No activity for 15 days"], note: { stands: "Quiet", next_action: "Call Dana" }, last_activity_at: "2026-10-18T00:00:00Z", update_asked_at: null }],
      escalations: [{ deal_id: "d1", deal_name: "Acme", owner: null, text: "Draft waiting (John told)", since: null, days: 7 }], commitments: [{ deal_id: "d2", deal_name: "Globex", owner: null, text: "Send the ROI", since: null, days: 2 }],
      decisions: [{ deal_id: "d3", deal_name: "Initech", owner: null, text: "Qualified or not", since: null, days: 1 }], drafts: [{ deal_id: "d4", deal_name: "Umbrella", owner: null, text: "Old draft", since: null, days: 3 }],
    }; // prettier-ignore
    show(<DayReviewPage />);
    expect(screen.getByText("Quiet")).toBeInTheDocument();
    expect(screen.getByText("Gone quiet")).toBeInTheDocument();
    for (const name of ["Escalations open", "Overdue commitments", "Qualified decisions pending", "Drafts waiting over 24 hours"]) expect(screen.getByRole("region", { name })).toBeInTheDocument();
    expect(within(screen.getByRole("region", { name: "Escalations open" })).getByText("7 business days")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Ask AE for update" }));
    await waitFor(() => expect(api.ask).toHaveBeenCalledWith("d1"));
  });

  it("waits a day for an answer, shows one when it comes, and it can go again after either", () => {
    const ago = (hours: number) => new Date(Date.now() - hours * 3_600_000).toISOString();
    const row = (deal_id: string, deal_name: string, over: object) => ({ deal_id, deal_name, stage_label: "Demo done", owner: { id: "u1", name: "Ada" }, engagement: { state: "gone_quiet", label: "Gone quiet", reason: "" }, flags: [], note: null, last_activity_at: null, update_asked_at: null, update_answered_at: null, update_answer: null, ...over });
    api.review = {
      deals: [row("d1", "Acme", { update_asked_at: ago(2) }), row("d2", "Globex", { update_asked_at: ago(50) }), row("d3", "Initech", { update_asked_at: ago(3), update_answered_at: ago(2), update_answer: "Send the pricing breakdown" })],
      escalations: [], commitments: [], decisions: [], drafts: [],
    }; // prettier-ignore
    show(<DayReviewPage />);
    expect(screen.getByRole("button", { name: /^Asked/ })).toBeDisabled();
    expect(screen.getAllByRole("button", { name: "Ask again" })).toHaveLength(2);
    expect(screen.getByText(/Ada answered .*: Send the pricing breakdown/)).toBeInTheDocument();
  });

  it("says when nothing needs a push", () => {
    api.review = { deals: [], escalations: [], commitments: [], decisions: [], drafts: [] };
    show(<DayReviewPage />);
    expect(screen.getByText("Nothing needs a push today")).toBeInTheDocument();
  });
});
