import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { ApprovalView } from "@/shared/api/generated/model";
import { ApprovalsPanel as Panel } from "./ApprovalsPanel";

const ApprovalsPanel = (props: Parameters<typeof Panel>[0]) => <MemoryRouter><Panel {...props} /></MemoryRouter>;

const api = vi.hoisted(() => ({ ask: vi.fn(), decide: vi.fn(), comment: vi.fn(), withdraw: vi.fn() }));
vi.mock("@/shared/api/generated/events/events", () => ({ askEventApproval: api.ask, decideEventApproval: api.decide, commentOnEventApproval: api.comment, withdrawEventApproval: api.withdraw }));

const approval = (fields: Partial<ApprovalView> = {}): ApprovalView => ({
  id: "a1", event_id: "e1", kind: "finance", status: "waiting", step: 1, steps: 2, mode: "all", amount_cents: 3350000, currency: "USD",
  waiting_on: [{ id: "u2", name: "Rakesh" }], requested_by: { id: "u1", name: "Abhinav" }, created_at: "2026-11-10T10:00:00Z", can_decide: false,
  decisions: [{ step: 0, decision: "approve", reason: "Within budget", decided_by: { id: "u3", name: "Satish" }, decided_at: "2026-11-11T09:30:00Z" }, { step: 0, decision: "comment", reason: "Invoice attached", decided_by: { id: "u1", name: "Abhinav" }, decided_at: "2026-11-11T10:00:00Z" }],
  ...fields,
} as ApprovalView);

beforeEach(() => Object.values(api).forEach((mock) => mock.mockReset().mockResolvedValue({ approvals: [] })));

describe("Approvals card", () => {
  it("shows who asked and when, each answer, the amount with currency and who is still needed", () => {
    render(<ApprovalsPanel eventId="e1" canEdit approvals={[approval()]} onChange={vi.fn()} />);
    expect(screen.getByText(/Asked by Abhinav,/)).toBeInTheDocument();
    expect(screen.getByTestId("still-needed")).toHaveTextContent("Still needed: Rakesh");
    expect(screen.getByText(/Satish: Approve\. Within budget \(/)).toBeInTheDocument();
    expect(screen.getByText(/Abhinav: Comment\. Invoice attached \(/)).toBeInTheDocument();
    expect(screen.getByText("$33,500")).toBeInTheDocument();
  });

  it("lets an approver say Go with no reason, and still asks for one to reject", async () => {
    render(<ApprovalsPanel eventId="e1" canEdit approvals={[approval({ can_decide: true })]} onChange={vi.fn()} />);
    expect(screen.getByRole("button", { name: "No go" })).toBeDisabled();
    fireEvent.click(screen.getByRole("button", { name: "Go" }));
    await waitFor(() => expect(api.decide).toHaveBeenCalledWith("a1", { decision: "go", reason: null }));
  });

  it("adds a comment without answering", async () => {
    render(<ApprovalsPanel eventId="e1" canEdit approvals={[approval()]} onChange={vi.fn()} />);
    const button = screen.getByRole("button", { name: "Comment" });
    expect(button).toBeDisabled();
    fireEvent.change(screen.getByLabelText("Reason or comment"), { target: { value: " Please attach the quote " } });
    fireEvent.click(button);
    await waitFor(() => expect(api.comment).toHaveBeenCalledWith("a1", { text: "Please attach the quote" }));
    expect(api.decide).not.toHaveBeenCalled();
  });

  it("sends the currency, which starts as the event's own", async () => {
    render(<ApprovalsPanel eventId="e1" canEdit currency="GBP" approvals={[]} onChange={vi.fn()} />);
    expect(screen.getByLabelText("Currency")).toHaveValue("GBP");
    fireEvent.change(screen.getByLabelText("Amount"), { target: { value: "1128" } });
    fireEvent.change(screen.getByLabelText("What for"), { target: { value: "Booth setup" } });
    fireEvent.click(screen.getByRole("button", { name: "Ask" }));
    await waitFor(() => expect(api.ask).toHaveBeenCalledWith("e1", expect.objectContaining({ kind: "expense", amount_cents: 112800, currency: "GBP", description: "Booth setup" })));
  });

  it("asks with a vendor, which defaults to the event's organiser when left empty, and links to the request page", async () => {
    render(<ApprovalsPanel eventId="e1" canEdit organiser="Example Organiser" approvals={[approval()]} onChange={vi.fn()} />);
    expect(screen.getByText("Vendor: Example Organiser")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Open the request" })).toHaveAttribute("href", "/approvals/a1");
    expect(screen.getByLabelText("Vendor")).toHaveAttribute("placeholder", "Vendor (default: Example Organiser)");
    fireEvent.change(screen.getByLabelText("What for"), { target: { value: "AV hire" } });
    fireEvent.click(screen.getByRole("button", { name: "Ask" }));
    await waitFor(() => expect(api.ask).toHaveBeenLastCalledWith("e1", expect.objectContaining({ vendor: null })));
    fireEvent.change(screen.getByLabelText("What for"), { target: { value: "AV hire" } });
    fireEvent.change(screen.getByLabelText("Vendor"), { target: { value: " Acme AV " } });
    fireEvent.click(screen.getByRole("button", { name: "Ask" }));
    await waitFor(() => expect(api.ask).toHaveBeenLastCalledWith("e1", expect.objectContaining({ vendor: "Acme AV" })));
  });
});
