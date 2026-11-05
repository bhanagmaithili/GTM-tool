import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { TooltipProvider, toast } from "@/shared/ui";
import { LinkedInDialog } from "./LinkedInDialog";

const state = vi.hoisted(() => ({
  reach: { linkedin: { live: true } } as Record<string, unknown>,
  on: false,
  connected: false,
  sendTyped: vi.fn(),
  steps: [] as { status: string }[],
  me: { id: "u1" } as Record<string, unknown>,
  url: "https://www.linkedin.com/in/ana" as string | null,
  saveLinkedInStatus: vi.fn(),
  createActivity: vi.fn(),
  refresh: vi.fn(),
  check: vi.fn(),
  watchtower: {} as Record<string, unknown>,
}));

vi.mock("@/shared/api/generated/prospects/prospects", () => ({
  useGetProspect: () => ({ data: { id: "p1", name: "Ana Lee", linkedin_url: state.url, linkedin_status: null } }),
  useGetProspectReach: () => ({ data: state.reach, isPending: false }),
}));
vi.mock("@/shared/api/generated/sequences/sequences", () => ({
  useGetProspectSequences: () => ({ data: { current: { runs: [{ task_id: "t1", body: "Hi Ana, from the step" }] } } }),
}));
vi.mock("@/shared/api/generated/linkedin-send/linkedin-send", () => ({
  useGetMyLinkedinSend: () => ({ data: { on: state.on, connected: state.connected, ...state.watchtower }, isFetching: false, refetch: vi.fn() }),
  sendTypedLinkedin: state.sendTyped,
  useGetContactLinkedinSend: () => ({ data: { steps: state.steps } }),
}));
vi.mock("@/shared/api/legacyCalls", () => ({ saveLinkedInStatus: state.saveLinkedInStatus, createActivity: state.createActivity }));
vi.mock("@/shared/session/me", () => ({ useMe: () => ({ data: state.me }) }));
vi.mock("@/features/calls/useRefreshTouches", () => ({ useRefreshTouches: () => state.refresh }));
vi.mock("@/shared/api/generated/outreach/outreach", () => ({ checkMessage: state.check, readMessageTone: async () => ({ ran: true, flags: [], note: null }) }));

const close = vi.fn();

function show(taskId?: string) {
  render(
    <MemoryRouter>
      <TooltipProvider>
        <LinkedInDialog target={{ prospectId: "p1", name: "Ana Lee", taskId }} onClose={close} />
      </TooltipProvider>
    </MemoryRouter>,
  );
}

describe("LinkedInDialog", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    state.reach = { linkedin: { live: true } };
    state.on = false;
    state.connected = false;
    state.sendTyped.mockResolvedValue({ id: "i1", note: "Watchtower will send it." });
    state.steps = [];
    state.me = { id: "u1" };
    state.url = "https://www.linkedin.com/in/ana";
    Object.assign(navigator, { clipboard: { writeText: vi.fn().mockResolvedValue(undefined) } });
    state.check.mockResolvedValue({ stops: [], flags: [], fixes: [], fixed_text: null });
  });

  it("holds Copy and open until a long block or a placeholder is fixed, and can still be marked sent", async () => {
    state.check.mockResolvedValue({ stops: ["It still has a placeholder in it: {{company}}. Fill that in first."], flags: [], fixes: [], fixed_text: null });
    show();
    fireEvent.change(screen.getByLabelText(/Message/), { target: { value: "Hello {{company}}" } });
    expect(await screen.findByText(/placeholder/)).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /Copy and open in LinkedIn/ })).toBeNull();
    expect(screen.getByRole("button", { name: /Copy and open in LinkedIn/ })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Mark sent" })).toBeEnabled();
  });

  it("checks a connection request as one and a message as the other", async () => {
    show();
    fireEvent.change(screen.getByLabelText(/Message/), { target: { value: "Hello there" } });
    await waitFor(() => expect(state.check).toHaveBeenCalledWith(expect.objectContaining({ channel: "linkedin_connect", body: "Hello there" })));
    fireEvent.click(screen.getByRole("radio", { name: "Message" }));
    await waitFor(() => expect(state.check).toHaveBeenCalledWith(expect.objectContaining({ channel: "linkedin_message" })));
  });

  it("says plainly the CRM can't send, and has no Send button", () => {
    show();
    expect(screen.getByText(/The CRM can't send on LinkedIn/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /^send/i })).toBeNull();
  });

  it("copies what they typed and opens the profile", async () => {
    show();
    fireEvent.change(screen.getByLabelText(/Message/), { target: { value: "Hello Ana" } });
    const link = screen.getByRole("link", { name: /Copy and open in LinkedIn/ });
    expect(link).toHaveAttribute("href", "https://www.linkedin.com/in/ana");
    expect(link).toHaveAttribute("target", "_blank");
    fireEvent.click(link);
    await waitFor(() => expect(navigator.clipboard.writeText).toHaveBeenCalledWith("Hello Ana"));
  });

  it("logs only when they mark it sent, and never says the CRM sent it", async () => {
    const success = vi.spyOn(toast, "success");
    show();
    fireEvent.change(screen.getByLabelText(/Message/), { target: { value: "Hello Ana" } });
    expect(state.createActivity).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Mark sent" }));
    await waitFor(() => expect(state.createActivity).toHaveBeenCalled());
    expect(state.createActivity).toHaveBeenCalledWith(expect.objectContaining({ type: "linkedin", contact_id: "p1", content: "Connection request: Hello Ana" }));
    expect(state.saveLinkedInStatus).toHaveBeenCalledWith("p1", "sent", undefined);
    await waitFor(() => expect(success).toHaveBeenCalled());
    expect(success.mock.calls[0][0]).toBe("LinkedIn message logged");
    expect(String(success.mock.calls[0][1]?.description)).toContain("You sent it on LinkedIn");
    success.mockRestore();
  });

  it("fills in a step's words, and marking it sent completes the step", async () => {
    show("t1");
    expect(screen.getByLabelText(/Message/)).toHaveValue("Hi Ana, from the step");
    fireEvent.click(screen.getByRole("button", { name: "Mark sent" }));
    await waitFor(() => expect(state.saveLinkedInStatus).toHaveBeenCalledWith("p1", "sent", "t1"));
  });

  it("with Watchtower connected, says Send goes from your LinkedIn", () => {
    state.on = true;
    state.connected = true;
    show();
    expect(screen.getByText(/sends these words from your LinkedIn/)).toBeInTheDocument();
  });

  it("warns when Watchtower already has something waiting for them", () => {
    state.steps = [{ status: "approved" }];
    show();
    expect(screen.getByText(/would reach them twice/)).toBeInTheDocument();
  });

  it("gives someone who shouldn't hear from us nothing live", () => {
    state.reach = { linkedin: { live: false, reason: "Marked do not contact." } };
    show();
    expect(screen.getByRole("alert")).toHaveTextContent("Marked do not contact.");
    expect(screen.queryByRole("button", { name: "Mark sent" })).toBeNull();
    expect(screen.queryByRole("link", { name: /LinkedIn/ })).toBeNull();
  });

  it("is read-only while viewing as someone", () => {
    state.me = { id: "u1", impersonated_by: "admin", view_only: true };
    show();
    expect(screen.queryByRole("button", { name: "Mark sent" })).toBeNull();
    expect(screen.queryByRole("link", { name: /LinkedIn/ })).toBeNull();
    expect(screen.getByLabelText(/Message/)).toBeDisabled();
  });

  it("says when there's no profile, and can still be marked", () => {
    state.url = null;
    show();
    expect(screen.getByText(/no LinkedIn profile on file/)).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /LinkedIn/ })).toBeNull();
    expect(screen.getByRole("button", { name: "Mark sent" })).toBeInTheDocument();
  });

  it("sends the typed words through Watchtower when it's connected", async () => {
    state.on = true;
    state.connected = true;
    show();
    fireEvent.change(screen.getByRole("textbox"), { target: { value: "Hi Ana" } });
    fireEvent.click(screen.getByRole("button", { name: /Send through Watchtower/ }));
    await waitFor(() => expect(state.sendTyped).toHaveBeenCalledWith("p1", { kind: "connect", text: "Hi Ana" }));
    expect(state.saveLinkedInStatus).not.toHaveBeenCalled();
    expect(close).toHaveBeenCalled();
  });

  it("holds Send through Watchtower while the words can't be read, and reads them once when it's pressed", async () => {
    state.on = true;
    state.connected = true;
    state.check.mockResolvedValue({ stops: ["It's one long block with no line breaks"], flags: [], fixes: [], fixed_text: null });
    show();
    fireEvent.change(screen.getByRole("textbox"), { target: { value: "One long block" } });
    expect(await screen.findByRole("alert")).toHaveTextContent("one long block");
    expect(screen.getByRole("button", { name: /Send through Watchtower/ })).toBeDisabled();
    expect(state.sendTyped).not.toHaveBeenCalled();
  });

  it("says so and goes by hand when Watchtower is on but has never checked in", () => {
    state.on = true;
    show();
    expect(screen.getByText(/hasn't checked in from your browser/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Send through Watchtower/ })).not.toBeInTheDocument();
  });

  it("points a written campaign step at Review & send, where it's approved", () => {
    state.on = true;
    state.connected = true;
    show("t1");
    expect(screen.getByText(/Watchtower will send this after you approve it/)).toBeInTheDocument();
    expect(screen.getByRole("textbox")).toHaveValue("Hi Ana, from the step");
    expect(screen.getByRole("link", { name: "Review & send" })).toHaveAttribute("href", "/review-send");
    expect(screen.queryByRole("button", { name: /Send through Watchtower/ })).not.toBeInTheDocument();
  });

  it("stops Send and Copy and open when Watchtower is out of date, and still logs what's already gone", async () => {
    state.on = true;
    state.connected = true;
    state.watchtower = { update_required: true, min_version: "0.3.3", version: "0.3.0", download_url: "https://drive.google.com/uc?export=download&id=file1" };
    show();
    fireEvent.change(await screen.findByLabelText("Message"), { target: { value: "Hi Ana" } });
    fireEvent.click(await screen.findByRole("button", { name: /Send through Watchtower/ }));
    expect(await screen.findByRole("dialog", { name: /Update Watchtower/ })).toBeInTheDocument();
    expect(state.sendTyped).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Not now" }));
    fireEvent.click(screen.getByRole("link", { name: /Copy and open in LinkedIn/ }));
    expect(await screen.findByRole("dialog", { name: /Update Watchtower/ })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Not now" }));
    fireEvent.click(screen.getByRole("button", { name: "Mark sent" }));
    await waitFor(() => expect(state.createActivity).toHaveBeenCalled());
    state.watchtower = {};
    state.on = false;
    state.connected = false;
  });
});
