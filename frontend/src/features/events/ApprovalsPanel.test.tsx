import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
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
  it("shows who asked, the amount with currency, who is still needed, and each answer once the history is opened", () => {
    render(<ApprovalsPanel eventId="e1" canEdit approvals={[approval()]} onChange={vi.fn()} />);
    expect(screen.getByText(/Asked by Abhinav,/)).toBeInTheDocument();
    expect(screen.getByTestId("still-needed")).toHaveTextContent("Waiting for Rakesh");
    expect(screen.getByText("$33,500")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "History (2)" }));
    expect(screen.getByText(/Satish/).closest("li")).toHaveTextContent(/Satish: Approve\. Within budget \(/);
    expect(screen.getByText(/Abhinav/, { selector: "li span" }).closest("li")).toHaveTextContent(/Abhinav: Comment\. Invoice attached \(/);
  });

  it("folds the history by default, shows its count, and expands it", () => {
    render(<ApprovalsPanel eventId="e1" canEdit approvals={[approval()]} onChange={vi.fn()} />);
    const toggle = screen.getByRole("button", { name: "History (2)" });
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByText(/Within budget/)).not.toBeInTheDocument();
    fireEvent.click(toggle);
    expect(toggle).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByText(/Within budget/)).toBeInTheDocument();
  });

  it("puts the decision bar before the history", () => {
    render(<ApprovalsPanel eventId="e1" canEdit approvals={[approval({ can_decide: true })]} onChange={vi.fn()} />);
    const bar = screen.getByTestId("decision-bar");
    const history = screen.getByRole("button", { name: "History (2)" });
    expect(bar.compareDocumentPosition(history) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    for (const name of ["Go", "Go with changes", "No go", "More info", "Comment"]) expect(within(bar).getByRole("button", { name })).toBeInTheDocument();
  });

  it("shows someone who cannot decide who the request is waiting for, with no decision buttons", () => {
    render(<ApprovalsPanel eventId="e1" canEdit={false} approvals={[approval({ waiting_on: [{ id: "u2", name: "Rakesh" }, { id: "u4", name: "Dana" }] })]} onChange={vi.fn()} />);
    expect(screen.getByText("Waiting for Rakesh, Dana")).toBeInTheDocument();
    for (const name of ["Go", "Go with changes", "No go", "More info", "Comment"]) expect(screen.queryByRole("button", { name })).not.toBeInTheDocument();
    expect(screen.queryByLabelText("Reason or comment")).not.toBeInTheDocument();
  });

  it("collapses a decided request to one line and puts the waiting ones first", () => {
    render(<ApprovalsPanel eventId="e1" canEdit approvals={[approval({ id: "done", status: "approved", decided_at: "2026-11-12T10:00:00Z" }), approval({ id: "open", kind: "commercial" })]} onChange={vi.fn()} />);
    const cards = screen.getAllByTestId("approval-request");
    expect(cards[0]).toHaveTextContent("Commercial");
    expect(cards[1]).toHaveTextContent("Approved");
    expect(within(cards[1]).queryByText(/Asked by/)).not.toBeInTheDocument();
    fireEvent.click(within(cards[1]).getAllByRole("button")[0]);
    expect(within(cards[1]).getByText(/Asked by/)).toBeInTheDocument();
  });

  it("humanises a kind and status it has no label for, and survives an unusual currency code", () => {
    render(<ApprovalsPanel eventId="e1" canEdit={false} approvals={[approval({ kind: "some_new_kind" as never, status: "more_info", currency: "XX" })]} onChange={vi.fn()} />);
    expect(screen.getByText("Some new kind")).toBeInTheDocument();
    expect(screen.getByText("More info needed")).toBeInTheDocument();
  });

  it("labels every field on the Ask form, in one column, with no fixed widths", () => {
    render(<ApprovalsPanel eventId="e1" canEdit organiser="Example Organiser" approvals={[]} onChange={vi.fn()} />);
    for (const label of ["What to ask for", "Amount", "Currency", "What for", "Vendor", "Note"]) expect(screen.getByLabelText(label)).toBeInTheDocument();
    const form = screen.getByTestId("ask-form");
    expect(form.className).toContain("grid-cols-1");
    expect(form.innerHTML).not.toMatch(/\bw-(20|28|44|56|64)\b/);
  });

  it("shows the currency chosen in full, including one that is not on the usual list", () => {
    render(<ApprovalsPanel eventId="e1" canEdit currency="CHF" approvals={[]} onChange={vi.fn()} />);
    const select = screen.getByLabelText("Currency") as HTMLSelectElement;
    expect(select).toHaveValue("CHF");
    expect(select.selectedOptions[0]).toHaveTextContent("CHF");
    expect(Array.from(select.options).map((option) => option.value)).toEqual(expect.arrayContaining(["CHF", "USD", "GBP", "INR", "EUR"]));
  });

  it("shows a message instead of sending an amount that is not a number, or a small request with nothing in it", async () => {
    render(<ApprovalsPanel eventId="e1" canEdit approvals={[]} onChange={vi.fn()} />);
    fireEvent.click(screen.getByRole("button", { name: "Ask" }));
    expect(screen.getByText("Say what the small request is for.")).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("What for"), { target: { value: "AV" } });
    fireEvent.change(screen.getByLabelText("Amount"), { target: { value: "abc" } });
    fireEvent.click(screen.getByRole("button", { name: "Ask" }));
    expect(screen.getByText(/Enter the amount as a number/)).toBeInTheDocument();
    expect(api.ask).not.toHaveBeenCalled();
    fireEvent.change(screen.getByLabelText("Amount"), { target: { value: "1,200.50" } });
    fireEvent.click(screen.getByRole("button", { name: "Ask" }));
    await waitFor(() => expect(api.ask).toHaveBeenCalledWith("e1", expect.objectContaining({ amount_cents: 120050 })));
  });

  it("shows dates in words, with the exact time on hover", () => {
    render(<ApprovalsPanel eventId="e1" canEdit approvals={[approval()]} onChange={vi.fn()} />);
    const time = screen.getByText(/ago|yesterday|last|month|year/);
    expect(time.tagName).toBe("TIME");
    expect(time).toHaveAttribute("title");
  });

  it("asks before withdrawing", async () => {
    render(<ApprovalsPanel eventId="e1" canEdit approvals={[approval()]} onChange={vi.fn()} />);
    fireEvent.click(screen.getByRole("button", { name: "Withdraw" }));
    expect(api.withdraw).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Yes, withdraw" }));
    await waitFor(() => expect(api.withdraw).toHaveBeenCalledWith("a1"));
  });

  it("lets an approver say Go with no reason, and still asks for one to reject", async () => {
    render(<ApprovalsPanel eventId="e1" canEdit approvals={[approval({ can_decide: true })]} onChange={vi.fn()} />);
    expect(screen.getByRole("button", { name: "No go" })).toHaveAttribute("aria-disabled", "true");
    fireEvent.click(screen.getByRole("button", { name: "Go" }));
    await waitFor(() => expect(api.decide).toHaveBeenCalledWith("a1", { decision: "go", reason: null }));
  });

  it("keeps reason-required buttons solid; pressed with no reason they send nothing, show a hint and focus the box", () => {
    render(<ApprovalsPanel eventId="e1" canEdit approvals={[approval({ can_decide: true })]} onChange={vi.fn()} />);
    for (const name of ["Go with changes", "No go", "More info", "Comment"]) {
      const button = screen.getByRole("button", { name });
      expect(button).not.toBeDisabled();
      fireEvent.click(button);
      expect(screen.getByRole("alert")).toHaveTextContent("Add a reason to use this");
      expect(button).toHaveAttribute("aria-describedby", screen.getByRole("alert").id);
      expect(screen.getByLabelText("Reason or comment")).toHaveFocus();
    }
    expect(api.decide).not.toHaveBeenCalled();
    expect(api.comment).not.toHaveBeenCalled();
    fireEvent.change(screen.getByLabelText("Reason or comment"), { target: { value: "x" } });
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("sends the same answer as before once a reason is given", async () => {
    render(<ApprovalsPanel eventId="e1" canEdit approvals={[approval({ can_decide: true })]} onChange={vi.fn()} />);
    fireEvent.change(screen.getByLabelText("Reason or comment"), { target: { value: "Cut the AV" } });
    fireEvent.click(screen.getByRole("button", { name: "Go with changes" }));
    await waitFor(() => expect(api.decide).toHaveBeenCalledWith("a1", { decision: "go_with_changes", reason: "Cut the AV" }));
  });

  it("adds a comment without answering", async () => {
    render(<ApprovalsPanel eventId="e1" canEdit approvals={[approval()]} onChange={vi.fn()} />);
    const button = screen.getByRole("button", { name: "Comment" });
    expect(button).toHaveAttribute("aria-disabled", "true");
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
    expect(screen.getByText("Leave empty to use Example Organiser")).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("What for"), { target: { value: "AV hire" } });
    fireEvent.click(screen.getByRole("button", { name: "Ask" }));
    await waitFor(() => expect(api.ask).toHaveBeenLastCalledWith("e1", expect.objectContaining({ vendor: null })));
    fireEvent.change(screen.getByLabelText("What for"), { target: { value: "AV hire" } });
    fireEvent.change(screen.getByLabelText("Vendor"), { target: { value: " Acme AV " } });
    fireEvent.click(screen.getByRole("button", { name: "Ask" }));
    await waitFor(() => expect(api.ask).toHaveBeenLastCalledWith("e1", expect.objectContaining({ vendor: "Acme AV" })));
  });
});
