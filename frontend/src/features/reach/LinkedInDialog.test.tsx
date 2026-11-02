import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { TooltipProvider, toast } from "@/shared/ui";
import { LinkedInDialog } from "./LinkedInDialog";

const state = vi.hoisted(() => ({
  reach: { linkedin: { live: true } } as Record<string, unknown>,
  on: false,
  steps: [] as { status: string }[],
  me: { id: "u1" } as Record<string, unknown>,
  url: "https://www.linkedin.com/in/ana" as string | null,
  saveLinkedInStatus: vi.fn(),
  createActivity: vi.fn(),
  refresh: vi.fn(),
  check: vi.fn(),
}));

vi.mock("@/shared/api/generated/prospects/prospects", () => ({
  useGetProspect: () => ({ data: { id: "p1", name: "Ana Lee", linkedin_url: state.url, linkedin_status: null } }),
  useGetProspectReach: () => ({ data: state.reach, isPending: false }),
}));
vi.mock("@/shared/api/generated/sequences/sequences", () => ({
  useGetProspectSequences: () => ({ data: { current: { runs: [{ task_id: "t1", body: "Hi Ana, from the step" }] } } }),
}));
vi.mock("@/shared/api/generated/linkedin-send/linkedin-send", () => ({
  useGetMyLinkedinSend: () => ({ data: { on: state.on } }),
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

  it("with Watchtower on, says this one still goes by hand, and points to the approved path", () => {
    state.on = true;
    show();
    expect(screen.getByText(/This one goes by hand/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Review & send" })).toHaveAttribute("href", "/review-send");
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
    state.me = { id: "u1", impersonated_by: "admin" };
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
});
