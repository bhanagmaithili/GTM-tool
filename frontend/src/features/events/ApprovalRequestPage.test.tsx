import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import ApprovalRequestPage from "./ApprovalRequestPage";

const state = vi.hoisted(() => ({
  data: null as unknown,
  me: { role: "marketing", is_admin: false, capabilities: ["manage_events"] } as { role: string; is_admin: boolean; capabilities: string[] },
  role: "marketing",
  note: vi.fn(),
  link: vi.fn(),
  edit: vi.fn(),
  decide: vi.fn(),
  invalidate: vi.fn(),
}));
vi.mock("@tanstack/react-query", async (load) => ({ ...(await load<object>()), useQueryClient: () => ({ invalidateQueries: state.invalidate }) }));
vi.mock("@/shared/api/generated/events/events", () => ({
  useApprovalRequestDetail: () => ({ data: state.data, isLoading: false, error: null }),
  getApprovalRequestDetailQueryKey: (id: string) => [`/api/v2/events/approvals/${id}`],
  addApprovalNote: state.note,
  linkApprovalDocument: state.link,
  correctApprovalRequest: state.edit,
  decideFromTheApprovalsPage: state.decide,
}));
vi.mock("@/shared/session/me", () => ({ useMe: () => ({ data: state.me }) }));
vi.mock("@/shared/session/auth", () => ({ useAuth: () => ({ user: { role: state.role } }) }));

const request = (fields: object = {}) => ({
  id: "a1", kind: "finance", status: "waiting", mode: "all", amount_cents: 3350000, currency: "USD", purpose: "Sponsorship package", vendor: "Example Organiser", vendor_is_default: true, created_at: "2026-11-10T10:00:00Z",
  event: { id: "e1", name: "Example Summit", date_start: "2026-12-01", date_end: "2026-12-03", organiser: "Example Organiser", city: "London", location: "London, UK" },
  requested_by: { id: "u1", name: "Abhinav" }, still_needed: [{ id: "u2", name: "Rakesh" }], can_decide: false, can_note: true, can_link: true, can_edit: true, decisions: [],
  linked_documents: [{ id: "d1", kind: "quote", filename: "Quote.pdf", url: "https://drive.google.com/file/d/abc/view", created_at: "2026-11-09T10:00:00Z", archived: false }],
  available_documents: [{ id: "d2", kind: "agreement", filename: "Agreement.pdf", url: "https://drive.google.com/file/d/def/view", created_at: "2026-11-09T11:00:00Z", archived: false }],
  history: [
    { id: "h1", kind: "ask", text: "Sponsorship package", by: { id: "u1", name: "Abhinav" }, at: "2026-11-10T10:00:00Z" },
    { id: "h2", kind: "note", text: "Quote attached", by: { id: "u1", name: "Abhinav" }, at: "2026-11-10T11:00:00Z" },
    { id: "h3", kind: "decision", decision: "approve", text: "Within budget", by: { id: "u3", name: "Satish" }, at: "2026-11-11T09:30:00Z" },
    { id: "h4", kind: "email", text: "Approval needed: Example Summit, 33,500 USD", by: { id: "u1", name: "Abhinav" }, at: "2026-11-11T09:31:00Z" },
  ],
  ...fields,
});

const open = () => render(<MemoryRouter initialEntries={["/approvals/a1"]}><Routes><Route path="/approvals/:id" element={<ApprovalRequestPage />} /></Routes></MemoryRouter>);

beforeEach(() => {
  for (const mock of [state.note, state.link, state.edit, state.decide, state.invalidate]) mock.mockReset().mockResolvedValue({});
  state.role = "marketing";
  state.me = { role: "marketing", is_admin: false, capabilities: ["manage_events"] };
  state.data = request();
});

describe("Approval request page", () => {
  it("shows what it is for, the amount, the vendor, who asked, who is still needed and the documents", () => {
    open();
    expect(screen.getByText("Example Summit")).toBeInTheDocument();
    expect(screen.getByText("$33,500")).toBeInTheDocument();
    expect(screen.getByText("Sponsorship package", { selector: "p" })).toBeInTheDocument();
    expect(screen.getByText(/Example Organiser/, { selector: "p" })).toHaveTextContent("the event's organiser");
    expect(screen.getByText(/Asked by Abhinav on/)).toBeInTheDocument();
    expect(screen.getByText("Still needed: Rakesh")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Quote\.pdf/ })).toHaveAttribute("href", "https://drive.google.com/file/d/abc/view");
  });

  it("shows one history with who and when for notes, answers and emails", () => {
    open();
    const items = screen.getAllByRole("listitem").filter((item) => item.closest("ol"));
    expect(items).toHaveLength(4);
    expect(items[1]).toHaveTextContent("Abhinav");
    expect(items[1]).toHaveTextContent("Note: Quote attached");
    expect(items[2]).toHaveTextContent("Satish");
    expect(items[2]).toHaveTextContent("Approve. Within budget");
    expect(items[3]).toHaveTextContent("Email queued: Approval needed: Example Summit, 33,500 USD");
  });

  it("shows an emailed reply as a note by email, with the not-a-decision hint, and no answer buttons change", () => {
    state.data = request({
      history: [
        { id: "h1", kind: "ask", text: "Sponsorship package", by: { id: "u1", name: "Abhinav" }, at: "2026-11-10T10:00:00Z" },
        { id: "h2", kind: "email_reply", text: "Approved, go ahead", hint: "This reply is not a decision. Approve or reject in the CRM.", by: { id: "u2", name: "Satish" }, at: "2026-11-11T09:00:00Z" },
        { id: "h3", kind: "email_reply", text: "Looks fine", hint: null, by: { id: "u3", name: "Raghav" }, at: "2026-11-11T10:00:00Z" },
      ],
    });
    open();
    const items = screen.getAllByRole("listitem").filter((item) => item.closest("ol"));
    expect(items[1]).toHaveTextContent("Note by email from Satish");
    expect(items[1]).toHaveTextContent("Approved, go ahead");
    expect(items[1]).toHaveTextContent("This reply is not a decision. Approve or reject in the CRM.");
    expect(items[2]).toHaveTextContent("Note by email from Raghav");
    expect(items[2]).not.toHaveTextContent("not a decision");
    expect(state.decide).not.toHaveBeenCalled();
  });

  it("adds a note without answering", async () => {
    open();
    const button = screen.getByRole("button", { name: "Add a note" });
    expect(button).toBeDisabled();
    fireEvent.change(screen.getByLabelText("Add a note"), { target: { value: " Which vendor? " } });
    fireEvent.click(button);
    await waitFor(() => expect(state.note).toHaveBeenCalledWith("a1", { text: "Which vendor?" }));
    expect(state.decide).not.toHaveBeenCalled();
    await waitFor(() => expect(state.invalidate).toHaveBeenCalled());
  });

  it("links a document of the event for the people the server allows", async () => {
    open();
    fireEvent.change(screen.getByLabelText("Document to link"), { target: { value: "d2" } });
    fireEvent.click(screen.getByRole("button", { name: "Link a document" }));
    await waitFor(() => expect(state.link).toHaveBeenCalledWith("a1", { document_id: "d2" }));
  });

  it("hides linking, editing and the answers where the server says no, as for Finance", () => {
    state.role = "finance";
    state.me = { role: "finance", is_admin: false, capabilities: ["view_event_finance"] };
    state.data = request({ can_link: false, can_edit: false });
    open();
    expect(screen.queryByLabelText("Document to link")).toBeNull();
    expect(screen.queryByRole("button", { name: "Edit the request" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Go" })).toBeNull();
    expect(screen.queryByRole("link", { name: "Example Summit" })).toBeNull();
    expect(screen.getByRole("button", { name: "Add a note" })).toBeInTheDocument();
  });

  it("answers with the finance-safe endpoint: Go needs no reason, a no does", async () => {
    state.data = request({ can_decide: true });
    open();
    expect(screen.getByRole("button", { name: "No go" })).toBeDisabled();
    fireEvent.click(screen.getByRole("button", { name: "Go" }));
    await waitFor(() => expect(state.decide).toHaveBeenCalledWith("a1", { decision: "go", reason: null }));
  });

  it("lets whoever asked correct the amount and vendor", async () => {
    open();
    fireEvent.click(screen.getByRole("button", { name: "Edit the request" }));
    fireEvent.change(screen.getByLabelText("Amount"), { target: { value: "40000" } });
    fireEvent.change(screen.getByLabelText("Vendor"), { target: { value: "Venue Co" } });
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
    await waitFor(() => expect(state.edit).toHaveBeenCalledWith("a1", { amount_cents: 4000000, currency: "USD", vendor: "Venue Co", description: "Sponsorship package" }));
  });

  it("sends people who are not offered the page home", () => {
    state.role = "ae";
    state.me = { role: "ae", is_admin: false, capabilities: [] };
    open();
    expect(screen.queryByText("Example Summit")).toBeNull();
  });
});
