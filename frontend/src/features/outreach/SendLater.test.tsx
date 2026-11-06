import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import type { DraftCard } from "@/shared/api/generated/model";
import { TooltipProvider } from "@/shared/ui";
import { DraftPanel } from "./DraftPanel";
import { SendLater, theirClock, whyNot } from "./SendLater";

const api = vi.hoisted(() => ({ later: vi.fn(), approve: vi.fn(), open: vi.fn(), tone: vi.fn(), slots: vi.fn() }));
vi.mock("@/shared/api/generated/linkedin-send/linkedin-send", () => ({ useGetMyLinkedinSend: () => ({ data: undefined, isFetching: false, refetch: vi.fn() }) }));
vi.mock("@/shared/api/generated/outreach/outreach", () => ({
  approveOutreachDraft: api.approve, approveOutreachDraftLater: api.later, getSendSlots: api.slots, discardOutreachDraft: vi.fn(), editOutreachDraft: vi.fn(), markOutreachDraftSent: vi.fn(), openOutreachDraft: api.open, readOutreachDraftTone: api.tone,
  regenerateOutreachDraft: vi.fn(), retryOutreachDraft: vi.fn(), sendOutreachDraftManually: vi.fn(), skipOutreachDraft: vi.fn(), unapproveOutreachDraft: vi.fn(),
})); // prettier-ignore
vi.mock("./PauseCampaignButton", () => ({ PauseCampaignButton: () => null }));

const NOW = new Date("2026-11-06T12:00:00");
const local = (date: Date) => `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}-${String(date.getDate()).padStart(2, "0")}T${String(date.getHours()).padStart(2, "0")}:${String(date.getMinutes()).padStart(2, "0")}`;

describe("which times Send later takes", () => {
  it("is a real time, at least five minutes ahead and within 90 days", () => {
    expect(whyNot("", NOW)).toMatch(/Pick a date and time/);
    expect(whyNot(local(new Date(NOW.getTime() + 60_000)), NOW)).toMatch(/at least 5 minutes/);
    expect(whyNot(local(new Date(NOW.getTime() + 91 * 86_400_000)), NOW)).toMatch(/within the next 90 days/);
    expect(whyNot(local(new Date(NOW.getTime() + 26 * 3_600_000)), NOW)).toBeNull();
  });
});

describe("Send later suggestions and both clocks", () => {
  const found = (fields: object = {}) => ({ their_zone: "America/Chicago", their_zone_is_a_guess: false, your_zone: "Europe/London", daily_limit: 30, notes: [], slots: [{ at: new Date(Date.now() + 30 * 3_600_000).toISOString(), their: "tue 8 jan, 9:00 am", yours: "tue 8 jan, 3:00 pm" }], ...fields });

  it("offers times inside their hours with both clocks, and a click picks one", async () => {
    api.slots.mockResolvedValue(found({ notes: ["Mon 7 Jan is full: 30 of 30 already scheduled from your inboxes."] }));
    render(<SendLater loadSlots={(tz) => api.slots("d1", { tz })} onPick={vi.fn()} />);
    fireEvent.click(screen.getByRole("button", { name: /Send later/ }));
    const slot = await screen.findByRole("button", { name: /tue 8 jan, 9:00 am their time · tue 8 jan, 3:00 pm yours/ });
    expect(screen.getByText(/Mon 7 Jan is full: 30 of 30/)).toBeInTheDocument();
    fireEvent.click(slot);
    expect((screen.getByLabelText("Send on") as HTMLInputElement).value).not.toBe("");
    expect(api.slots).toHaveBeenCalledWith("d1", { tz: expect.any(String) });
    expect((screen.getByRole("button", { name: "Approve for then" }) as HTMLButtonElement).disabled).toBe(false);
  });

  it("shows a picked time on their clock too", () => {
    const text = theirClock("2030-01-08T09:00", "America/Chicago");
    expect(text).toMatch(/their time \(Chicago\)/);
    expect(theirClock("", "America/Chicago")).toBeNull();
    expect(theirClock("2030-01-08T09:00", null)).toBeNull();
  });
});

describe("Send later", () => {
  it("hands the picked time over, and won't take one that's too soon", async () => {
    const pick = vi.fn().mockResolvedValue(undefined);
    render(<SendLater onPick={pick} />);
    fireEvent.click(screen.getByRole("button", { name: /Send later/ }));
    const approve = screen.getByRole("button", { name: "Approve for then" }) as HTMLButtonElement;
    expect(approve.disabled).toBe(true);

    fireEvent.change(screen.getByLabelText("Send on"), { target: { value: local(new Date(Date.now() + 60_000)) } });
    expect(approve.disabled).toBe(true);
    expect(screen.getByText(/at least 5 minutes from now/)).toBeInTheDocument();

    const at = new Date(Date.now() + 26 * 3_600_000);
    fireEvent.change(screen.getByLabelText("Send on"), { target: { value: local(at) } });
    fireEvent.click(approve);
    await waitFor(() => expect(pick).toHaveBeenCalled());
    expect(Math.abs((pick.mock.calls[0][0] as Date).getTime() - at.getTime())).toBeLessThan(60_000);
  });
});

describe("an email card", () => {
  const card = (fields: object = {}): DraftCard =>
    ({
      id: "d1", enrollment_id: "e1", channel: "email", channel_label: "Email", step_index: 2, step_total: 10, goal: "Their pain", sequence_name: "Beacon 19-day", status: "draft", thread: "new", subject: "Hello", body: "Hi Dana", ps_line: null, edited: false,
      updated_with_signal: false, drafting: false, error: null, opened: true, due_at: "2026-11-06T15:00:00Z", approved_at: null, scheduled_for: null, hold_reason: null, task_id: null, contact: { id: "c1", name: "Dana Lee", title: "VP", email: "dana@acme.com", email_sendable: true, phone: null, linkedin_url: null, timezone: null },
      account: { id: "a1", name: "Acme", domain: "acme.com" }, ...fields,
    }) as unknown as DraftCard;

  function show(found: DraftCard) {
    api.open.mockResolvedValue({ card: found, signals: [], touches: [], inputs: null });
    api.tone.mockResolvedValue({ ran: true, flags: [], note: null });
    api.later.mockResolvedValue(undefined);
    render(
      <MemoryRouter>
        <TooltipProvider>
          <DraftPanel card={found} readOnly={false} onDone={vi.fn()} onChanged={vi.fn()} onCall={vi.fn()} />
        </TooltipProvider>
      </MemoryRouter>,
    );
  }

  it("is approved for the time picked, as an instant", async () => {
    show(card());
    fireEvent.click(await screen.findByRole("button", { name: /Send later/ }));
    const at = new Date(Date.now() + 30 * 3_600_000);
    fireEvent.change(screen.getByLabelText("Send on"), { target: { value: local(at) } });
    fireEvent.click(screen.getByRole("button", { name: "Approve for then" }));

    await waitFor(() => expect(api.later).toHaveBeenCalledWith("d1", { send_after: expect.stringMatching(/^2026|^20\d\d-/) }));
    const sent = new Date((api.later.mock.calls[0][1] as { send_after: string }).send_after);
    expect(Math.abs(sent.getTime() - at.getTime())).toBeLessThan(60_000);
    expect(api.approve).not.toHaveBeenCalled();
  });

  it("says when one approved for later goes", async () => {
    show(card({ status: "approved", send_after: new Date(Date.now() + 30 * 3_600_000).toISOString() }));
    expect(await screen.findByText(/You approved it for later: it goes at/)).toBeInTheDocument();
  });
});
