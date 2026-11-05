import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { Deliveries, DeliveryItem } from "@/shared/api/generated/model";
import { TooltipProvider } from "@/shared/ui";
import { WhatWentOut } from "./WhatWentOut";

const api = vi.hoisted(() => ({ data: null as unknown, retry: vi.fn(), skip: vi.fn(), byHand: vi.fn(), taskByHand: vi.fn(), invalidate: vi.fn(), watchtower: undefined as unknown }));

vi.mock("@tanstack/react-query", async (load) => ({ ...(await load<object>()), useQueryClient: () => ({ invalidateQueries: api.invalidate }) }));
vi.mock("@/shared/api/generated/linkedin-send/linkedin-send", () => ({ useGetMyLinkedinSend: () => ({ data: api.watchtower, isFetching: false, refetch: vi.fn() }) }));
vi.mock("@/shared/api/generated/outreach/outreach", () => ({
  useGetDeliveries: () => ({ data: api.data }),
  getGetDeliveriesQueryKey: () => ["deliveries"],
  getGetReviewPageQueryKey: () => ["review"],
  retryOutreachStep: api.retry,
  skipOutreachStep: api.skip,
  outreachStepDoneByHand: api.byHand,
  retryOutreachTask: vi.fn(),
  skipOutreachTask: vi.fn(),
  outreachTaskDoneByHand: api.taskByHand,
}));

const item = (fields: Partial<DeliveryItem> = {}): DeliveryItem => ({ kind: "step", id: "s1", contact_id: "c1", name: "Michael Harnum", account: "ESG", channel: "linkedin_connect", channel_label: "LinkedIn connect", state: "needs_you", reason: "LinkedIn shows no Connect for this person (Follow only). Message them another way, or skip.", at: null, next_attempt_at: null, attempt: 1, attempts_max: 3, inbox_email: null, subject: null, body: "Hi Michael", email: "m@esg.example", linkedin_url: "https://www.linkedin.com/in/michael", timezone: null, from_go_live: false, earlier: false, reason_code: "no_connect", ...fields }) as DeliveryItem;
const board = (items: DeliveryItem[], fields: Partial<Deliveries> = {}): Deliveries => ({ rep: { id: "u1", name: "Jacob" }, can_choose_rep: false, counts: { sent: items.filter((one) => one.state === "sent").length, queued: items.filter((one) => one.state === "queued").length, retrying: 0, needs_you: items.filter((one) => one.state === "needs_you").length }, items, email_lines: [{ email: "jacob@beaconli.com", sent: 9, cap: 15, next_at: "2026-11-03T14:05:00Z" }], no_inbox: false, ...fields }) as Deliveries;

function show(at = "/") {
  render(
    <MemoryRouter initialEntries={[at]}>
      <TooltipProvider>
        <WhatWentOut />
      </TooltipProvider>
    </MemoryRouter>,
  );
  return screen.getByRole("region", { name: "What went out today" });
}

describe("What went out today", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    api.watchtower = undefined;
    for (const fn of [api.retry, api.skip, api.byHand, api.taskByHand]) fn.mockResolvedValue(undefined);
  });

  it("counts everything, opens on what needs them, and goes red", () => {
    api.data = board([item(), item({ id: "s2", state: "queued", name: "Dana", channel: "email", channel_label: "Email", at: "2026-11-03T14:05:00Z", reason: null }), item({ id: "s3", state: "sent", name: "Sam", at: "2026-11-03T13:00:00Z", reason: null })]);
    const card = show();
    expect(card).toHaveTextContent("1 sent · 1 queued · 0 retrying · 1 need you");
    expect(card.className).toContain("border-danger");
    expect(within(card).getByText("Michael Harnum")).toBeTruthy();
    expect(within(card).getByText(/no Connect/)).toBeTruthy();
    expect(within(card).queryByText("Dana")).toBeNull();
    expect(within(card).getByText(/Emails today: 9 of 15 from jacob@beaconli.com · next at/)).toBeTruthy();
  });

  it("shows when each queued one goes, and today's sends", () => {
    api.data = board([item({ id: "s2", state: "queued", name: "Dana", channel: "email", channel_label: "Email", at: "2026-11-03T14:05:00Z", reason: null }), item({ id: "s3", state: "sent", name: "Sam", channel: "email", at: "2026-11-03T13:00:00Z", inbox_email: "jacob@beaconli.com", reason: null })]);
    const card = show();
    expect(within(card).getByText(/Goes out at .* \(your time\)/)).toBeTruthy();
    fireEvent.click(within(card).getByRole("radio", { name: /Sent 1/ }));
    expect(within(card).getByText(/^Sent .* from jacob@beaconli.com\.$/)).toBeTruthy();
    expect(card.className).not.toContain("border-danger");
  });

  it("offers Retry, Do it by hand and Skip", async () => {
    api.data = board([item()]);
    const card = show();
    fireEvent.click(within(card).getByRole("button", { name: /Retry/ }));
    await waitFor(() => expect(api.retry).toHaveBeenCalledWith("s1", { text: null }));
    fireEvent.click(within(card).getByRole("button", { name: /Skip/ }));
    await waitFor(() => expect(api.skip).toHaveBeenCalledWith("s1"));
  });

  it("opens LinkedIn with the words copied, and logs it when they say it went", async () => {
    const opened = vi.spyOn(window, "open").mockReturnValue(null);
    api.data = board([item()]);
    const card = show();
    fireEvent.click(within(card).getByRole("button", { name: /Do it by hand/ }));
    expect(opened).toHaveBeenCalledWith("https://www.linkedin.com/in/michael", "_blank", "noopener,noreferrer");
    const asked = await screen.findByRole("dialog", { name: "Done?" });
    expect(api.byHand).not.toHaveBeenCalled();
    fireEvent.click(within(asked).getByRole("button", { name: "Yes, it went" }));
    await waitFor(() => expect(api.byHand).toHaveBeenCalledWith("s1", {}));
    opened.mockRestore();
  });

  it("lets them change the words when the words were the problem", async () => {
    api.data = board([item({ reason_code: "note_too_long", reason: "The note is over 300 characters. Edit it and retry." })]);
    const card = show();
    fireEvent.click(within(card).getByRole("button", { name: /Retry/ }));
    const editing = await screen.findByRole("dialog", { name: /Edit the note/ });
    fireEvent.change(within(editing).getByLabelText("Note"), { target: { value: "Shorter." } });
    fireEvent.click(within(editing).getByRole("button", { name: /Retry with these words/ }));
    await waitFor(() => expect(api.retry).toHaveBeenCalledWith("s1", { text: "Shorter." }));
  });

  it("offers only Pause for a step to a Not a fit account, never Skip: nothing goes to them, by hand either", () => {
    api.data = board([item({ channel: "email", channel_label: "Email", reason_code: "not_a_fit", enrollment_id: "e1", account_id: "a1", account: "ESG", reason: "Not sent: ESG is marked Not a fit. Pause the account, or end the campaign." })]);
    const card = show();
    expect(within(card).getByText(/ESG is marked Not a fit/)).toBeTruthy();
    expect(within(card).queryByRole("button", { name: /Retry/ })).toBeNull();
    expect(within(card).queryByRole("button", { name: /Do it by hand/ })).toBeNull();
    expect(within(card).queryByRole("button", { name: /Skip/ })).toBeNull();
    expect(within(card).getByRole("button", { name: /Pause campaign/ })).toBeTruthy();
    expect(within(card).getByRole("button", { name: /Pause account/ })).toBeTruthy();
  });

  it("stops Retry when Watchtower is out of date", async () => {
    api.watchtower = { update_required: true, min_version: "0.3.3", version: "0.3.0", download_url: null };
    api.data = board([item()]);
    const card = show();
    fireEvent.click(within(card).getByRole("button", { name: /Retry/ }));
    expect(await screen.findByRole("dialog", { name: /Update Watchtower/ })).toBeTruthy();
    expect(api.retry).not.toHaveBeenCalled();
  });

  it("keeps go-live day's in their own group, and a closed task can be answered", async () => {
    api.data = board([item({ kind: "task", id: "t1", name: "Lena Ortiz", channel: "linkedin_task", channel_label: "LinkedIn", reason: "This LinkedIn task was closed without a log.", from_go_live: true, reason_code: "closed_without_log" }), item({ id: "s9", name: "New Person" })]);
    const card = show();
    expect(within(card).getByText("From go-live day")).toBeTruthy();
    expect(within(card).getByText("Since then")).toBeTruthy();
    const opened = vi.spyOn(window, "open").mockReturnValue(null);
    fireEvent.click(within(card).getAllByRole("button", { name: /Do it by hand/ })[0]);
    fireEvent.click(within(await screen.findByRole("dialog", { name: "Done?" })).getByRole("button", { name: "Yes, it went" }));
    await waitFor(() => expect(api.taskByHand).toHaveBeenCalledWith("t1", {}));
    opened.mockRestore();
  });

  it("says when no inbox can send", () => {
    api.data = board([], { email_lines: [], no_inbox: true });
    const card = show();
    expect(card).toHaveTextContent("No outreach inbox can send today");
    expect(within(card).getByRole("link", { name: /Connect one/ })).toHaveAttribute("href", "/settings/inboxes");
  });

  it("lights up the item Sort it out came for, and says how many more need them", () => {
    api.data = board([item({ id: "s1", name: "Jeff Harling" }), item({ id: "s2", name: "Dale Murphy" })]);
    const card = show("/my-day#delivery-step-s1");

    expect(within(card).getByText("1 more need you below.")).toBeTruthy();
    expect(card.querySelector("#delivery-step-s1")).toBeTruthy();
    expect(card.querySelector("#delivery-step-s2")).toBeTruthy();
  });

  it("says nothing extra when it's the only one", () => {
    api.data = board([item({ id: "s1" })]);
    const card = show("/my-day#delivery-step-s1");

    expect(within(card).queryByText(/more need you/)).toBeNull();
  });
});
