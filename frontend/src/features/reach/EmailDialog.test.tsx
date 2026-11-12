import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { TooltipProvider } from "@/shared/ui";
import { EmailDialog } from "./EmailDialog";
import type { EmailTarget } from "./reach";

const state = vi.hoisted(() => ({
  reach: { email: { live: true, reason: null }, call: { live: true }, linkedin: { live: true }, note: null } as Record<string, unknown>,
  gmail: { connected: true, has_send_scope: true, email_address: "rep@beacon.li" } as Record<string, unknown>,
  me: { id: "u1" } as Record<string, unknown>,
  sendEmail: vi.fn(),
  oneOff: { choices: [] } as Record<string, unknown>,
  sendOneOff: vi.fn(),
  saveEmailLog: vi.fn(),
  createActivity: vi.fn(),
  refresh: vi.fn(),
  check: vi.fn(),
  tone: vi.fn(),
  watchtower: undefined as unknown,
}));

vi.mock("@/shared/api/generated/linkedin-send/linkedin-send", () => ({ useGetMyLinkedinSend: () => ({ data: state.watchtower, isFetching: false, refetch: vi.fn() }) }));
vi.mock("@/shared/api/generated/prospects/prospects", () => ({
  useGetProspect: () => ({ data: { id: "p1", name: "Ana Lee", email: "ana@initech.example", sequence_status: null, email_check: null, email_sendable: true }, refetch: vi.fn() }),
  useGetProspectReach: () => ({ data: state.reach, isPending: false }),
}));
vi.mock("@/shared/api/legacyWork", () => ({ gmailStatus: async () => state.gmail, gmailConnectUrl: vi.fn(), sendEmail: state.sendEmail }));
vi.mock("@/shared/api/legacyCalls", () => ({ saveEmailLog: state.saveEmailLog, createActivity: state.createActivity }));
vi.mock("@/shared/session/me", () => ({ useMe: () => ({ data: state.me }) }));
vi.mock("@/features/calls/useRefreshTouches", () => ({ useRefreshTouches: () => state.refresh }));
vi.mock("@/features/prospects/EmailCheckBox", () => ({ EmailCheckBox: () => <p>Email may be wrong</p> }));
vi.mock("@/shared/api/generated/outreach/outreach", () => ({ checkMessage: state.check, readMessageTone: state.tone, getOneOffFrom: async () => state.oneOff, sendOneOff: state.sendOneOff }));

const close = vi.fn();

function show(target: EmailTarget = { prospectId: "p1", name: "Ana Lee" }) {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <TooltipProvider>
          <EmailDialog target={target} onClose={close} />
        </TooltipProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

const write = () => {
  fireEvent.change(screen.getByLabelText("Subject"), { target: { value: "Hello" } });
  fireEvent.change(screen.getByLabelText("Message"), { target: { value: "Hi Ana" } });
};

describe("EmailDialog", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    state.reach = { email: { live: true, reason: null }, call: { live: true }, linkedin: { live: true }, note: null };
    state.gmail = { connected: true, has_send_scope: true, email_address: "rep@beacon.li" };
    state.me = { id: "u1" };
    state.oneOff = { choices: [] };
    state.sendOneOff.mockResolvedValue({ from_email: "ada@beaconli.com", left_today: 11 });
    state.sendEmail.mockResolvedValue({ status: "sent" });
    state.check.mockResolvedValue({ stops: [], flags: [], fixes: [], fixed_text: null });
    state.tone.mockResolvedValue({ ran: true, flags: [], note: null });
  });

  it("reads a rep's words when they press Send, not as they type, and shows what it found with Send anyway", async () => {
    state.tone.mockResolvedValue({ ran: true, flags: ["It sounds like a template."], note: null });
    show();
    write();
    await screen.findByText("rep@beacon.li", undefined, { timeout: 1000 }).catch(() => undefined);
    expect(state.tone).not.toHaveBeenCalled();
    fireEvent.click(await screen.findByRole("button", { name: "Send" }));
    expect(await screen.findByText("It sounds like a template.")).toBeInTheDocument();
    expect(state.sendEmail).not.toHaveBeenCalled();
    expect(state.tone).toHaveBeenCalledTimes(1);
    fireEvent.click(screen.getByRole("button", { name: "Send anyway" }));
    await waitFor(() => expect(state.sendEmail).toHaveBeenCalledTimes(1));
    expect(state.tone).toHaveBeenCalledTimes(1);
  });

  it("reads again when the words change after a warning", async () => {
    state.tone.mockResolvedValueOnce({ ran: true, flags: ["It sounds like a template."], note: null });
    show();
    write();
    fireEvent.click(await screen.findByRole("button", { name: "Send" }));
    await screen.findByRole("button", { name: "Send anyway" });
    fireEvent.change(screen.getByLabelText("Message"), { target: { value: "Hi Ana, better words" } });
    expect(screen.queryByText("It sounds like a template.")).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Send" }));
    await waitFor(() => expect(state.sendEmail).toHaveBeenCalledTimes(1));
    expect(state.tone).toHaveBeenCalledTimes(2);
  });

  it("doesn't hold a send when the read didn't run", async () => {
    state.tone.mockResolvedValue({ ran: false, flags: [], note: "The tone read didn't run: AI isn't set up here. The rules above still ran." });
    show();
    write();
    fireEvent.click(await screen.findByRole("button", { name: "Send" }));
    await waitFor(() => expect(state.sendEmail).toHaveBeenCalledTimes(1));
  });

  it("doesn't hold a send when the read can't be reached", async () => {
    state.tone.mockRejectedValue(new Error("Offline"));
    show();
    write();
    fireEvent.click(await screen.findByRole("button", { name: "Send" }));
    await waitFor(() => expect(state.sendEmail).toHaveBeenCalledTimes(1));
  });

  it("says which inbox it goes from, sends on their timeline, and carries the thread", async () => {
    show({ prospectId: "p1", name: "Ana Lee", dealId: "d1", threadId: "t1", inReplyTo: "<m@x>", reply: true, subject: "Re: Hello" });
    expect((await screen.findAllByText("rep@beacon.li")).length).toBeGreaterThan(0);
    expect(screen.getAllByText("Sending from").length).toBeGreaterThan(0);
    expect(screen.getAllByText("Own email").length).toBeGreaterThan(0);
    expect(screen.getByText("Reply to Ana Lee")).toBeInTheDocument();
    expect(screen.getByLabelText("To")).toHaveValue("ana@initech.example");
    fireEvent.change(screen.getByLabelText("Message"), { target: { value: "Thanks" } });
    fireEvent.click(screen.getByRole("button", { name: "Send" }));
    await waitFor(() => expect(state.sendEmail).toHaveBeenCalled());
    expect(state.sendEmail).toHaveBeenCalledWith(expect.objectContaining({ to: "ana@initech.example", contact_id: "p1", deal_id: "d1", thread_id: "t1", in_reply_to: "<m@x>", subject: "Re: Hello", body: "Thanks" }));
    await waitFor(() => expect(close).toHaveBeenCalled());
  });

  it("offers Gmail beside Send, with what they wrote", async () => {
    show();
    await screen.findByRole("button", { name: "Send" });
    write();
    const link = screen.getByRole("link", { name: /Open in Gmail/ });
    expect(link.getAttribute("href")).toContain("mail.google.com");
    expect(link.getAttribute("href")).toContain("su=Hello");
    expect(link.getAttribute("href")).toContain("body=Hi+Ana");
    expect(link).toHaveAttribute("target", "_blank");
  });

  it("gives someone who shouldn't hear from us no way to send, and says why", async () => {
    state.reach = { email: { live: false, reason: "Marked do not contact." } };
    show();
    expect(await screen.findByRole("alert")).toHaveTextContent("Marked do not contact.");
    expect(screen.queryByRole("button", { name: "Send" })).toBeNull();
    expect(screen.queryByRole("link", { name: /Open in Gmail/ })).toBeNull();
    expect(screen.queryByLabelText("Message")).toBeNull();
  });

  it("leaves someone who replied live, with a note", async () => {
    state.reach = { email: { live: true }, note: "They replied, so this is you answering them, outside any campaign." };
    show();
    expect(await screen.findByRole("button", { name: "Send" })).toBeInTheDocument();
    expect(screen.getByText(/They replied/)).toBeInTheDocument();
  });

  it("has no Send without a Gmail that can send, and says so", async () => {
    state.gmail = { connected: false };
    show();
    expect(await screen.findByRole("button", { name: "Connect Gmail" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Send" })).toBeNull();
    expect(screen.getByRole("link", { name: /Open in Gmail/ })).toBeInTheDocument();
  });

  it("is read-only while viewing as someone", async () => {
    state.me = { id: "u1", impersonated_by: "admin", view_only: true };
    show();
    expect(await screen.findByText(/read-only/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Send" })).toBeNull();
    expect(screen.queryByRole("link", { name: /Open in Gmail/ })).toBeNull();
    expect(screen.getByLabelText("Message")).toBeDisabled();
  });

  it("shows what the server refused, keeps the words, and doesn't say it went", async () => {
    state.sendEmail.mockRejectedValue(new Error("Not sent: no@x.example. Marked do not contact."));
    show();
    await screen.findByRole("button", { name: "Send" });
    write();
    fireEvent.click(screen.getByRole("button", { name: "Send" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Not sent: no@x.example");
    expect(screen.getByLabelText("Message")).toHaveValue("Hi Ana");
    expect(close).not.toHaveBeenCalled();
    // Gmail isn't a way around it, and Send comes back once the address changes.
    expect(screen.queryByRole("link", { name: /Open in Gmail/ })).toBeNull();
    expect(screen.getByRole("button", { name: "Send" })).toBeDisabled();
    fireEvent.change(screen.getByLabelText("To"), { target: { value: "ok@initech.example" } });
    expect(screen.getByRole("button", { name: "Send" })).toBeEnabled();
    fireEvent.click(screen.getByRole("button", { name: "Send" }));
    await waitFor(() => expect(state.sendEmail).toHaveBeenCalledTimes(2));
    expect(state.sendEmail.mock.calls[1][0]).not.toHaveProperty("contact_id");
  });

  it("says it can't send yet when there's no Gmail, with no address to name", async () => {
    state.gmail = { connected: false };
    show();
    expect((await screen.findAllByText("no address yet")).length).toBeGreaterThan(0);
  });

  it("holds a long block until they take the fix, and never changes their words by itself", async () => {
    const block = "One long line of words. ".repeat(20).trim();
    const tidy = "Hi Ana,\n\nOne long line of words.\n\nBest,\nRep";
    state.check.mockResolvedValue({ stops: ["It's one long block with no line breaks"], flags: ["It opens on their job title."], fixes: ["Split the long block into short paragraphs"], fixed_text: tidy });
    show();
    await screen.findByRole("button", { name: "Send" });
    fireEvent.change(screen.getByLabelText("Subject"), { target: { value: "Hello" } });
    fireEvent.change(screen.getByLabelText("Message"), { target: { value: block } });
    expect(await screen.findByText(/one long block/)).toBeInTheDocument();
    expect(screen.getByText("It opens on their job title.")).toBeInTheDocument();
    expect(screen.getByLabelText("Message")).toHaveValue(block);
    expect(screen.getByRole("button", { name: "Send" })).toBeDisabled();
    state.check.mockResolvedValue({ stops: [], flags: [], fixes: [], fixed_text: null });
    fireEvent.click(screen.getByRole("button", { name: "Use this" }));
    expect(screen.getByLabelText("Message")).toHaveValue(tidy);
    await waitFor(() => expect(screen.getByRole("button", { name: "Send" })).toBeEnabled());
  });

  it("warns on tone without stopping the send", async () => {
    state.check.mockResolvedValue({ stops: [], flags: ['Stock phrase: "circle back". Say it in your own words.'], fixes: [], fixed_text: null });
    show();
    await screen.findByRole("button", { name: "Send" });
    write();
    expect(await screen.findByText(/Stock phrase/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Send" })).toBeEnabled();
  });

  it("asks before closing with words in it", async () => {
    show();
    await screen.findByRole("button", { name: "Send" });
    write();
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(close).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Keep writing" }));
    expect(screen.getByLabelText("Message")).toHaveValue("Hi Ana");
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    fireEvent.click(screen.getByRole("button", { name: "Discard" }));
    expect(close).toHaveBeenCalled();
  });

  it("only offers Mark sent when Gmail can't log it by itself", async () => {
    state.gmail = { connected: false };
    show();
    await screen.findByRole("button", { name: "Connect Gmail" });
    write();
    expect(screen.queryByRole("button", { name: "Mark sent" })).toBeNull();
    fireEvent.click(screen.getByRole("link", { name: /Open in Gmail/ }));
    fireEvent.click(screen.getByRole("button", { name: "Mark sent" }));
    await waitFor(() => expect(state.createActivity).toHaveBeenCalled());
    expect(state.saveEmailLog).toHaveBeenCalled();
    expect(state.sendEmail).not.toHaveBeenCalled();
  });

  it("tells a connected rep it logs by itself, with nothing to mark", async () => {
    state.gmail = { connected: true, has_send_scope: false };
    show();
    await screen.findByRole("button", { name: "Allow Gmail to send" });
    fireEvent.click(screen.getByRole("link", { name: /Open in Gmail/ }));
    expect(screen.getByRole("status")).toHaveTextContent("It lands on their timeline by itself");
    expect(screen.queryByRole("button", { name: "Mark sent" })).toBeNull();
  });

  it("stops the send and Open in Gmail when Watchtower is out of date", async () => {
    state.watchtower = { update_required: true, min_version: "0.3.3", version: "0.3.0", download_url: "https://drive.google.com/uc?export=download&id=file1" };
    show();
    write();
    const send = await screen.findByRole("button", { name: /^Send$/ });
    await waitFor(() => expect(send).toBeEnabled());
    fireEvent.click(send);
    expect(await screen.findByRole("dialog", { name: /Update Watchtower to 0\.3\.3 first/ })).toBeInTheDocument();
    expect(state.sendEmail).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Not now" }));
    fireEvent.click(screen.getByRole("link", { name: /Open in Gmail/ }));
    expect(await screen.findByRole("dialog", { name: /Update Watchtower/ })).toBeInTheDocument();
    state.watchtower = undefined;
  });
  describe("choosing the From", () => {
    const two = {
      choices: [
        { inbox_id: "i1", email: "ada@beaconli.com", kind: "alias", left_today: 12, usable: true, reason: null, signature: "Ada\nBeacon" },
        { inbox_id: "i2", email: "ada@trybeacon.co", kind: "mailbox", left_today: 0, usable: false, reason: "Today's limit on this inbox is used up." },
      ],
    };

    it("defaults to the rep's own mailbox and sends as before", async () => {
      state.oneOff = two;
      show();
      const pick = (await screen.findAllByLabelText("Sending from"))[0] as HTMLSelectElement;
      expect(pick.value).toBe("");
      expect(screen.getAllByRole("option", { name: "rep@beacon.li (your own email)" }).length).toBeGreaterThan(0);
      expect((screen.getAllByRole("option", { name: "ada@trybeacon.co (today's limit used up)" })[0] as HTMLOptionElement).disabled).toBe(true);
      write();
      fireEvent.click(screen.getByRole("button", { name: "Send" }));
      await waitFor(() => expect(state.sendEmail).toHaveBeenCalled());
      expect(state.sendOneOff).not.toHaveBeenCalled();
    });

    it("sends from the outreach inbox the rep picks, with what it has left", async () => {
      state.oneOff = two;
      show();
      fireEvent.change((await screen.findAllByLabelText("Sending from"))[0], { target: { value: "i1" } });
      expect(screen.getAllByText("Outreach inbox").length).toBeGreaterThan(0);
      write();
      fireEvent.click(screen.getByRole("button", { name: "Send" }));
      await waitFor(() => expect(state.sendOneOff).toHaveBeenCalledWith({ inbox_id: "i1", contact_id: "p1", subject: "Hello", body: "Hi Ana" }));
      expect(state.sendEmail).not.toHaveBeenCalled();
    });

    it("keeps an outreach inbox to their own address with no CC", async () => {
      state.oneOff = two;
      show();
      fireEvent.change((await screen.findAllByLabelText("Sending from"))[0], { target: { value: "i1" } });
      write();
      fireEvent.change(screen.getByLabelText("CC"), { target: { value: "boss@initech.example" } });
      expect(screen.getByText(/goes to their own address only, with no CC/)).toBeTruthy();
      expect((screen.getByRole("button", { name: "Send" }) as HTMLButtonElement).disabled).toBe(true);
    });

    it("shows no choice and says why for someone on a live deal", async () => {
      state.oneOff = { own_only: "They're on a live deal, so this goes from your own mailbox.", choices: [] };
      show();
      expect((await screen.findAllByText("They're on a live deal, so this goes from your own mailbox.")).length).toBeGreaterThan(0);
      expect(screen.queryByLabelText("Sending from")).toBeNull();
    });

    it("offers no choice on a deal's email or a reply in a thread", async () => {
      state.oneOff = two;
      show({ prospectId: "p1", name: "Ana Lee", dealId: "d1" });
      await screen.findAllByText("rep@beacon.li");
      expect(screen.queryByLabelText("Sending from")).toBeNull();
    });
  });
});
