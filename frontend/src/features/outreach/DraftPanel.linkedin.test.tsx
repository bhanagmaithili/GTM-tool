import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { DraftCard } from "@/shared/api/generated/model";
import { TooltipProvider } from "@/shared/ui";
import { DraftPanel } from "./DraftPanel";
import { DraftRow } from "./DraftRow";
import { plannedWhen } from "./goesOut";

const api = vi.hoisted(() => ({ open: vi.fn(), edit: vi.fn(), markSent: vi.fn(), unapprove: vi.fn(), regenerate: vi.fn(), tone: vi.fn(), approve: vi.fn(), opened: vi.fn() }));

vi.mock("@/shared/api/generated/linkedin-send/linkedin-send", () => ({ useGetMyLinkedinSend: () => ({ data: undefined, isFetching: false, refetch: vi.fn() }) }));
vi.mock("@/shared/api/generated/outreach/outreach", () => ({
  approveOutreachDraft: api.approve, outreachDraftLinkedinOpened: api.opened, discardOutreachDraft: vi.fn(), editOutreachDraft: api.edit, markOutreachDraftSent: api.markSent, openOutreachDraft: api.open, readOutreachDraftTone: api.tone, regenerateOutreachDraft: api.regenerate, sendOutreachDraftManually: vi.fn(), skipOutreachDraft: vi.fn(), unapproveOutreachDraft: api.unapprove,
})); // prettier-ignore
vi.mock("./PauseCampaignButton", () => ({ PauseCampaignButton: () => null }));

const card = (fields: Partial<DraftCard> = {}): DraftCard => ({
  id: "d1", enrollment_id: "e1", channel: "linkedin_connect", channel_label: "LinkedIn connection", step_index: 1, step_total: 5, goal: null, sequence_name: "Beacon 19-day", status: "draft", thread: "new", subject: null, body: "Hi Dana, let's connect.", ps_line: null, edited: false, updated_with_signal: false, drafting: false, error: null, opened: true,
  due_at: "2026-11-03T15:00:00Z", approved_at: null, scheduled_for: null, sent_at: null, hold_reason: null, task_id: null, contact: { id: "c1", name: "Dana Lee", title: "VP", email: "dana@acme.com", email_sendable: true, phone: null, linkedin_url: "https://www.linkedin.com/in/dana", timezone: "America/New_York", buying_role: null, why_this_person: null, email_check: null },
  account: { id: "a1", name: "Acme", domain: "acme.com" }, ...fields,
}) as DraftCard; // prettier-ignore

const waiting = (fields: Partial<DraftCard> = {}) => card({ status: "approved", watchtower: "Waiting", delivery_state: "queued", approved_at: "2026-11-03T15:00:00Z", ...fields });

function show(found: DraftCard, onChanged = vi.fn(), sends?: boolean, onDone = vi.fn()) {
  api.open.mockResolvedValue({ card: found, signals: [], touches: [], inputs: null });
  render(
    <MemoryRouter>
      <TooltipProvider>
        <DraftPanel card={found} readOnly={false} onDone={onDone} onChanged={onChanged} onCall={vi.fn()} watchtowerOn watchtowerSends={sends} />
      </TooltipProvider>
    </MemoryRouter>,
  );
  return onChanged;
}

describe("LinkedIn cards on Review & send", () => {
  const tab = { opener: {} as unknown, location: { href: "" }, close: vi.fn() };
  const copy = vi.fn();
  beforeEach(() => {
    vi.clearAllMocks();
    tab.location.href = "";
    vi.spyOn(window, "open").mockReturnValue(tab as unknown as Window);
    Object.defineProperty(navigator, "clipboard", { value: { writeText: copy }, configurable: true });
    copy.mockResolvedValue(undefined);
    api.markSent.mockResolvedValue(undefined);
    api.edit.mockResolvedValue(undefined);
    api.unapprove.mockResolvedValue(undefined);
    api.regenerate.mockResolvedValue(undefined);
  });

  it("Open link copies what's in the box and opens their LinkedIn, saving what's typed first, and changes nothing else (5 Nov 2026)", async () => {
    const changed = show(card());
    fireEvent.change(screen.getByRole("textbox"), { target: { value: "Edited note" } });
    fireEvent.click(screen.getByRole("button", { name: /Open link/ }));
    expect(copy).toHaveBeenCalledWith("Edited note");
    expect(window.open).toHaveBeenCalledWith("https://www.linkedin.com/in/dana", "_blank");
    await waitFor(() => expect(api.edit).toHaveBeenCalledWith("d1", { subject: "", body: "Edited note" }));
    // The card isn't approved, moved or marked: Mark sent finishes it.
    expect(api.markSent).not.toHaveBeenCalled();
    expect(changed).not.toHaveBeenCalled();
  });

  it("a message step opens the conversation the CRM has seen, a connection request always the profile, and nothing else is built", () => {
    const thread = "https://www.linkedin.com/messaging/thread/2-ABCdef123/";
    show(card({ channel: "linkedin_message", channel_label: "LinkedIn message", contact: { ...card().contact, thread_url: thread } }));
    fireEvent.click(screen.getByRole("button", { name: /Open link/ }));
    expect(window.open).toHaveBeenCalledWith(thread, "_blank");
    cleanup();
    show(card({ channel: "linkedin_message", channel_label: "LinkedIn message" }));
    fireEvent.click(screen.getByRole("button", { name: /Open link/ }));
    expect(window.open).toHaveBeenLastCalledWith("https://www.linkedin.com/in/dana", "_blank");  // no thread known: the profile, where they click Message
    cleanup();
    show(card({ contact: { ...card().contact, thread_url: thread } }));
    fireEvent.click(screen.getByRole("button", { name: /Open link/ }));
    expect(window.open).toHaveBeenLastCalledWith("https://www.linkedin.com/in/dana", "_blank");
  });

  it("is greyed out with no LinkedIn profile on file", () => {
    show(card({ contact: { ...card().contact, linkedin_url: null } }));
    expect(screen.getByRole("button", { name: /Open link/ })).toBeDisabled();
  });

  it("offers Open link, Mark sent and Regenerate on one waiting for Watchtower, taking it back first to rewrite", async () => {
    show(waiting());
    fireEvent.click(screen.getByRole("button", { name: /Open link/ }));
    expect(copy).toHaveBeenCalledWith("Hi Dana, let's connect.");
    fireEvent.click(screen.getByRole("button", { name: "Mark sent" }));
    await waitFor(() => expect(api.markSent).toHaveBeenCalledWith("d1", {}));
    fireEvent.click(screen.getByRole("button", { name: /Regenerate/ }));
    fireEvent.click(await screen.findByRole("button", { name: "Rewrite it" }));
    await waitFor(() => expect(api.regenerate).toHaveBeenCalled());
    expect(api.unapprove.mock.invocationCallOrder[0]).toBeLessThan(api.regenerate.mock.invocationCallOrder[0]);
  });

  it("a step held for Not a fit offers no Approve, Open link or Mark not fit (4 Nov 2026)", () => {
    show(card({ reason_code: "not_a_fit", delivery_state: "needs_you", delivery_reason: "Not sent: Fitch is marked Not a fit. Pause the account, or end the campaign." }));
    expect(screen.queryByRole("button", { name: /Approve/ })).toBeNull();
    expect(screen.queryByRole("button", { name: /Open link/ })).toBeNull();
    expect(screen.queryByRole("button", { name: /Mark not fit/ })).toBeNull();
    expect(screen.queryByRole("button", { name: /Skip/ })).toBeNull();
  });

  it("Clear empties the message box and saves it, so a request can go with no note", async () => {
    show(card());
    fireEvent.click(screen.getByRole("button", { name: /Clear/ }));
    expect(screen.getByRole("textbox")).toHaveValue("");
    await waitFor(() => expect(api.edit).toHaveBeenCalledWith("d1", { subject: "", body: "" }));
    expect(screen.queryByRole("button", { name: /Clear/ })).toBeNull();
  });
});

describe("a row waiting for Watchtower", () => {
  const row = (found: DraftCard) =>
    render(
      <MemoryRouter>
        <TooltipProvider>
          <ul>
            <DraftRow card={found} open={false} selected={false} readOnly={false} onToggle={vi.fn()} onTick={vi.fn()} onDone={vi.fn()} onChanged={vi.fn()} onCall={vi.fn()} />
          </ul>
        </TooltipProvider>
      </MemoryRouter>,
    );

  it("shows when the rep should send it on LinkedIn", () => {
    // The next weekday: a Saturday or Sunday is outside anyone's working days, which made this fail every Friday evening UTC.
    const tomorrow = new Date(Date.now() + 86_400_000);
    while ([0, 6].includes(tomorrow.getUTCDay())) tomorrow.setUTCDate(tomorrow.getUTCDate() + 1);
    // That day, 15:00 UTC: 10:00 in New York, inside their hours whenever this runs.
    row(waiting({ watchtower_planned_at: new Date(Date.UTC(tomorrow.getUTCFullYear(), tomorrow.getUTCMonth(), tomorrow.getUTCDate(), 15)).toISOString() }));
    expect(screen.getByText(/Send it on LinkedIn (today|tomorrow|\w{3},? \w+ \w+), about .* \(your time\)/)).toBeInTheDocument();
    expect(screen.queryByText("After their hours")).toBeNull(); // 10:00 in New York.
  });

  it("shows Held on every step held for Not a fit or a rejected person, by the card's own rule", () => {
    // A draft the page marks before approval (a rejected person, or a LinkedIn step not yet checked at send time) has status "draft".
    row(card({ reason_code: "not_a_fit", delivery_state: "needs_you" }));
    expect(screen.getByText("Held")).toBeInTheDocument();
    expect(screen.queryByRole("checkbox")).toBeNull();
  });

  it("flags a planned time after their working hours", () => {
    row(waiting({ watchtower_planned_at: "2026-11-04T01:00:00Z" })); // 20:00 in New York.
    expect(screen.getByText("After their hours")).toBeInTheDocument();
  });
});

describe("The time to send on LinkedIn", () => {
  const now = new Date(2026, 10, 4, 17, 5);
  it("always says the day, never a bare time already past today", () => {
    expect(plannedWhen(new Date(2026, 10, 4, 18, 30).toISOString(), now)).toMatch(/^Send it on LinkedIn today, about 6:30 pm/);
    expect(plannedWhen(new Date(2026, 10, 5, 12, 19).toISOString(), now)).toMatch(/^Send it on LinkedIn tomorrow, about 12:19 pm \(your time\)$/);
    expect(plannedWhen(new Date(2026, 10, 9, 9, 0).toISOString(), now)).not.toMatch(/today|tomorrow/);
    expect(plannedWhen(new Date(2026, 10, 4, 12, 19).toISOString(), now)).toBe("Send it on LinkedIn now, then press Mark sent");
  });
});

describe("Approve and open link", () => {
  const tab = { opener: {} as unknown, location: { href: "" }, close: vi.fn() };
  const copy = vi.fn();
  beforeEach(() => {
    vi.clearAllMocks();
    vi.spyOn(window, "open").mockReturnValue(tab as unknown as Window);
    Object.defineProperty(navigator, "clipboard", { value: { writeText: copy }, configurable: true });
    copy.mockResolvedValue(undefined);
    api.edit.mockResolvedValue(undefined);
  });

  it("when Watchtower only reads, the button says Approve and open link: it approves, copies the words, opens their LinkedIn and marks it opened (12 Nov 2026)", async () => {
    api.approve.mockResolvedValue(undefined);
    api.opened.mockResolvedValue(undefined);
    const done = vi.fn();
    const changed = show(card(), vi.fn(), false, done);
    expect(screen.queryByRole("button", { name: /Watchtower sends/ })).toBeNull();
    expect(screen.queryByRole("button", { name: /^Open link/ })).toBeNull(); // Approve and open link already does it: no second button
    fireEvent.click(screen.getByRole("button", { name: /Approve and open link/ }));
    await waitFor(() => expect(api.approve).toHaveBeenCalledWith("d1"));
    await waitFor(() => expect(window.open).toHaveBeenCalledWith("https://www.linkedin.com/in/dana", "_blank"));
    await waitFor(() => expect(copy).toHaveBeenCalledWith("Hi Dana, let's connect."));
    await waitFor(() => expect(api.opened).toHaveBeenCalledWith("d1"));
    await waitFor(() => expect(done).toHaveBeenCalled());
    expect(changed).toBeDefined();
  });

  it("when the page says an older Watchtower still sends, the button never claims Watchtower sends: it is Approve & next, with Open link beside it", () => {
    show(card(), vi.fn(), true);
    expect(screen.getByRole("button", { name: /^Open link/ })).toBeTruthy();
    expect(screen.getByRole("button", { name: /Approve & next/ })).toBeTruthy();
    expect(screen.queryByRole("button", { name: /Watchtower sends/ })).toBeNull();
    expect(screen.queryByRole("button", { name: /Approve and open link/ })).toBeNull();
    cleanup();
    show(card());
    expect(screen.getByRole("button", { name: /Approve & next/ })).toBeTruthy();
  });

  it("a message step opens the conversation, not the profile, when the CRM has seen it (12 Nov 2026)", async () => {
    api.approve.mockResolvedValue(undefined);
    api.opened.mockResolvedValue(undefined);
    show(card({ channel: "linkedin_message", channel_label: "LinkedIn message", contact: { ...card().contact, thread_url: "https://www.linkedin.com/messaging/thread/2-ABC/" } }), vi.fn(), false);
    fireEvent.click(screen.getByRole("button", { name: /Approve and open link/ }));
    await waitFor(() => expect(window.open).toHaveBeenCalledWith("https://www.linkedin.com/messaging/thread/2-ABC/", "_blank"));
  });
});
