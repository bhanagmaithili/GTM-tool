import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { WaitingHeldList, WaitingSummaryLine } from "./WaitingHeldList";
import { WaitingUpcoming } from "./WaitingUpcoming";

const api = vi.hoisted(() => ({ end: vi.fn(), keep: vi.fn() }));
vi.mock("@/shared/api/generated/outreach/outreach", () => ({ outreachWaitingEnd: api.end, outreachWaitingKeep: api.keep, getGetReviewPageQueryKey: () => ["review"], getGetReviewCountQueryKey: () => ["count"] }));

const one = (n: number, fields: object = {}) => ({ enrollment_id: `e${n}`, contact_id: `c${n}`, name: `Person ${n}`, account: "Parked Co", kind: "not_a_fit", key: `not_a_fit:k${n}`, note: "Parked Co is marked Not a fit.", ...fields });
const view = (ui: React.ReactNode) => render(<QueryClientProvider client={new QueryClient()}><MemoryRouter>{ui}</MemoryRouter></QueryClientProvider>);

describe("Waiting campaigns that won't start", () => {
  beforeEach(() => vi.clearAllMocks());
  it("is one line with the count, opening on a click, and gone when nobody is held", () => {
    view(<WaitingHeldList held={[one(1), one(2), one(3, { kind: "account_hold", note: "Acme is on hold." })]} />);
    expect(screen.getByRole("button", { name: /2 held as Not a fit, 1 on an account on hold/ })).toBeTruthy();
    expect(screen.queryByRole("link", { name: "Person 1" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: /2 held as Not a fit/ }));
    expect(screen.getByRole("link", { name: "Person 1" }).getAttribute("href")).toBe("/prospects/c1");
    expect(screen.getByText(/Acme is on hold\./)).toBeTruthy();
    view(<WaitingHeldList held={[]} />);
    expect(screen.getAllByRole("region").length).toBe(1);
  });

  it("End campaign asks first, then ends that person with the reason as the page showed it", async () => {
    api.end.mockResolvedValue({ done: 1, skipped: 0 });
    view(<WaitingHeldList held={[one(1)]} />);
    fireEvent.click(screen.getByRole("button", { name: /held as Not a fit/ }));
    fireEvent.click(screen.getByRole("button", { name: "End campaign" }));
    expect(api.end).not.toHaveBeenCalled();
    fireEvent.click(await screen.findByRole("button", { name: "End campaign", hidden: false }));
    await waitFor(() => expect(api.end).toHaveBeenCalledWith({ items: [{ enrollment_id: "e1", key: "not_a_fit:k1" }] }));
  });

  it("End all says how many first and sends the whole group", async () => {
    api.end.mockResolvedValue({ done: 2, skipped: 0 });
    view(<WaitingHeldList held={[one(1), one(2)]} />);
    fireEvent.click(screen.getByRole("button", { name: /held as Not a fit/ }));
    fireEvent.click(screen.getByRole("button", { name: "End all Not a fit (2)" }));
    expect(await screen.findByText("End 2 campaigns?")).toBeTruthy();
    expect(api.end).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "End 2 campaigns" }));
    await waitFor(() => expect(api.end).toHaveBeenCalledWith({ items: [{ enrollment_id: "e1", key: "not_a_fit:k1" }, { enrollment_id: "e2", key: "not_a_fit:k2" }] }));
  });

  it("Keep waiting hides one line until its reason changes, with no question", async () => {
    api.keep.mockResolvedValue({ done: 1, skipped: 0 });
    view(<WaitingHeldList held={[one(1)]} />);
    fireEvent.click(screen.getByRole("button", { name: /held as Not a fit/ }));
    fireEvent.click(screen.getByRole("button", { name: "Keep waiting" }));
    await waitFor(() => expect(api.keep).toHaveBeenCalledWith({ items: [{ enrollment_id: "e1", key: "not_a_fit:k1" }] }));
  });
});

describe("People returning later", () => {
  const later = { enrollment_id: "e9", contact_id: "c9", name: "Ori Sandler", account: "Acme", starts_on: "2027-02-10", key: "starts_later:z", note: "Their campaign finished with no reply and you chose Nurture on 12 Nov. It starts again on 10 Feb, 90 days later." };

  it("shows Returns on a date with the reason, and can end the campaign", async () => {
    api.end.mockResolvedValue({ done: 1, skipped: 0 });
    view(<WaitingUpcoming later={[later]} onChanged={() => undefined} />);
    expect(screen.getByText(/Returns on/)).toBeTruthy();
    expect(screen.getByText(/you chose Nurture on 12 Nov/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "End campaign" }));
    fireEvent.click(await screen.findByRole("button", { name: "End campaign", hidden: false }));
    await waitFor(() => expect(api.end).toHaveBeenCalled());
  });

  it("shows nothing when nobody is scheduled", () => {
    const { container } = view(<WaitingUpcoming later={[]} onChanged={() => undefined} />);
    expect(container.textContent).toBe("");
  });
});

describe("What the room comes to", () => {
  it("says it once, with a link to the setting", () => {
    const note = "1,240 people waiting for room. Your inboxes send 70 a day; follow-ups due take 52 of that, so about 18 new people start a day. At this pace the last one starts in about 69 days.";
    const summary = { note, per_day: 70, follow_ups: 52, new_a_day: 18, days_to_clear: 69, link: "/settings/inboxes", link_label: "Change an inbox's cap or warm-up date" };
    render(
      <MemoryRouter>
        <WaitingSummaryLine summary={summary} waiting={1240} />
      </MemoryRouter>,
    );
    expect(screen.getByText(/about 18 new people start a day/)).toBeTruthy();
    expect(screen.getByRole("link", { name: "Change an inbox's cap or warm-up date" }).getAttribute("href")).toBe("/settings/inboxes");
  });

  it("shows the note as it comes, with the overdue follow-ups that stopped holding room", () => {
    const note = "12 people waiting for room. 3 overdue follow-ups no longer hold room. Your inboxes send 70 a day; follow-ups due take 52 of that, so about 18 new people start a day. At this pace the last one starts in about 1 day.";
    const summary = { note, per_day: 70, follow_ups: 52, new_a_day: 18, days_to_clear: 1, no_longer_holding: 3, link: "/settings/inboxes", link_label: "Change an inbox's cap or warm-up date" };
    render(
      <MemoryRouter>
        <WaitingSummaryLine summary={summary} waiting={12} />
      </MemoryRouter>,
    );
    expect(screen.getByText(/3 overdue follow-ups no longer hold room\. Your inboxes send 70 a day/)).toBeTruthy();
  });
});
