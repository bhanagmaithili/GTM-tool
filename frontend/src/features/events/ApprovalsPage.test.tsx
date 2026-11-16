import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import ApprovalsPage from "./ApprovalsPage";

const state = vi.hoisted(() => ({
  data: null as unknown,
  me: { role: "marketing", is_admin: false, capabilities: ["manage_events"] } as { role: string; is_admin: boolean; capabilities: string[] },
  role: "marketing",
  decide: vi.fn(),
  comment: vi.fn(),
  test: vi.fn(),
  params: vi.fn(),
  error: false,
  refetch: vi.fn(),
}));
vi.mock("@tanstack/react-query", async (load) => ({ ...(await load<object>()), useQueryClient: () => ({ invalidateQueries: vi.fn() }) }));
vi.mock("@/shared/api/generated/events/events", () => ({
  useListAllEventApprovals: (params: unknown) => (state.params(params), { data: state.error ? undefined : state.data, isLoading: false, error: state.error ? new Error("x") : null, refetch: state.refetch }),
  getListAllEventApprovalsQueryKey: () => ["/api/v2/events/approvals"],
  decideFromTheApprovalsPage: state.decide,
  commentFromTheApprovalsPage: state.comment,
  sendApprovalEmailTest: state.test,
}));
vi.mock("@/shared/session/me", () => ({ useMe: () => ({ data: state.me }) }));
vi.mock("@/shared/session/auth", () => ({ useAuth: () => ({ user: { role: state.role } }) }));

const request = (fields: object = {}) => ({
  id: "a1", kind: "finance", status: "waiting", amount_cents: 3350000, currency: "USD", purpose: "Sponsorship package", note: null, created_at: "2026-11-10T10:00:00Z", decided_at: null, outcome: null,
  event: { id: "e1", name: "Example Summit", date_start: "2026-12-01", date_end: "2026-12-03", organiser: "Example Organiser", city: "London", location: "London, UK" },
  requested_by: { id: "u1", name: "Abhinav" }, still_needed: [{ id: "u2", name: "Rakesh" }], can_decide: false,
  decisions: [{ step: 0, decision: "approve", reason: "Within budget", decided_by: { id: "u3", name: "Satish" }, decided_at: "2026-11-11T09:30:00Z" }],
  documents: [{ id: "d1", kind: "quote", filename: "Quote.pdf", url: "https://drive.google.com/file/d/abc/view", created_at: "2026-11-09T10:00:00Z", archived: false }],
  ...fields,
});

const open = () => render(<MemoryRouter initialEntries={["/approvals"]}><ApprovalsPage /></MemoryRouter>);

beforeEach(() => {
  state.decide.mockReset().mockResolvedValue({});
  state.comment.mockReset().mockResolvedValue({});
  state.params.mockReset();
  state.refetch.mockReset();
  state.error = false;
  state.test.mockReset().mockResolvedValue({ queued: 1, sent_to: "me@beacon.test", detail: "Test queued." });
  state.role = "marketing";
  state.me = { role: "marketing", is_admin: false, capabilities: ["manage_events"] };
  state.data = { items: [request()], waiting: 1, total: 3 };
});

describe("Approvals page", () => {
  it("lists a request with its event, amount, purpose, who asked and answered, who is still needed and the files", () => {
    open();
    expect(screen.getByText("Example Summit")).toBeInTheDocument();
    expect(screen.getByText("$33,500")).toBeInTheDocument();
    expect(screen.getByText(/London · .*Example Organiser/)).toBeInTheDocument();
    expect(screen.getByText("Sponsorship package")).toBeInTheDocument();
    expect(screen.getByText(/Asked by Abhinav, /)).toBeInTheDocument();
    expect(screen.getByText(/Satish: Approve\. Within budget/)).toBeInTheDocument();
    expect(screen.getByText("Still needed: Rakesh")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Quote\.pdf/ })).toHaveAttribute("href", "https://drive.google.com/file/d/abc/view");
    expect(screen.getByRole("radio", { name: "Waiting (1)" })).toBeInTheDocument();
  });

  it("starts on what is waiting and can show all", () => {
    open();
    expect(state.params).toHaveBeenLastCalledWith({ show: "waiting" });
    fireEvent.click(screen.getByRole("radio", { name: "All" }));
    expect(state.params).toHaveBeenLastCalledWith({ show: "all" });
  });

  it("links the event for people who may open it, and not for Finance", () => {
    const { unmount } = open();
    expect(screen.getByRole("link", { name: "Example Summit" })).toHaveAttribute("href", "/events/e1");
    unmount();
    state.role = "finance";
    state.me = { role: "finance", is_admin: false, capabilities: ["view_event_finance"] };
    open();
    expect(screen.queryByRole("link", { name: "Example Summit" })).toBeNull();
    expect(screen.getByText("Example Summit")).toBeInTheDocument();
  });

  it("offers answers only where the server says this person may answer, Go needs no reason, and a no does", async () => {
    state.me = { role: "finance", is_admin: false, capabilities: ["view_event_finance"] };
    state.role = "finance";
    state.data = { items: [request({ can_decide: true })], waiting: 1, total: 1 };
    open();
    expect(screen.getByRole("button", { name: "No go" })).toHaveAttribute("aria-disabled", "true");
    fireEvent.click(screen.getByRole("button", { name: "Go" }));
    await waitFor(() => expect(state.decide).toHaveBeenCalledWith("a1", { decision: "go", reason: null }));
  });

  it("shows no answer buttons when the person is not asked", () => {
    open();
    expect(screen.queryByRole("button", { name: "Go" })).toBeNull();
    expect(screen.queryByRole("button", { name: "No go" })).toBeNull();
  });

  it("sends a comment without answering", async () => {
    open();
    const button = screen.getByRole("button", { name: "Comment" });
    expect(button).toHaveAttribute("aria-disabled", "true");
    fireEvent.change(screen.getByLabelText("Comment"), { target: { value: " Is VAT recoverable? " } });
    fireEvent.click(button);
    await waitFor(() => expect(state.comment).toHaveBeenCalledWith("a1", { text: "Is VAT recoverable?" }));
    expect(state.decide).not.toHaveBeenCalled();
  });

  it("says plainly when nothing is waiting", () => {
    state.data = { items: [], waiting: 0, total: 0 };
    open();
    expect(screen.getByText("Nothing is waiting")).toBeInTheDocument();
  });

  it("sends people who are not offered the page home", () => {
    state.role = "ae";
    state.me = { role: "ae", is_admin: false, capabilities: [] };
    open();
    expect(screen.queryByText("Example Summit")).toBeNull();
  });

  it("shows the vendor and a link to the request's own page", () => {
    state.data = { items: [request({ vendor: "Example Organiser" })], waiting: 1, total: 1 };
    open();
    expect(screen.getByText("Example Organiser", { selector: "p" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Open the request" })).toHaveAttribute("href", "/approvals/a1");
  });

  it("offers the email test to admins only, and it sends nothing else", async () => {
    open();
    expect(screen.queryByRole("button", { name: "Send a test email to me" })).toBeNull();
    state.me = { role: "admin", is_admin: true, capabilities: [] };
    state.role = "admin";
    open();
    fireEvent.click(screen.getByRole("button", { name: "Send a test email to me" }));
    await waitFor(() => expect(state.test).toHaveBeenCalledTimes(1));
  });
});

describe("Approvals page layout", () => {
  it("shows each request as a compact card: kind, status, amount, event, who asked and when, vendor and who is still needed", () => {
    state.data = { items: [request({ kind: "expense", vendor: "Venue Co", still_needed: [{ id: "u2", name: "Rakesh" }, { id: "u4", name: "Satish" }] })], waiting: 1, total: 1 };
    open();
    const card = screen.getByRole("heading", { name: "Example Summit" }).closest("section") as HTMLElement;
    expect(card).toHaveTextContent("Small request");
    expect(card).toHaveTextContent("waiting");
    expect(card).toHaveTextContent("$33,500");
    expect(card).toHaveTextContent("Vendor: Venue Co");
    expect(card).toHaveTextContent("Still needed: Rakesh, Satish");
    expect(card).toHaveTextContent(/Asked by Abhinav, .*\(.*\)/);
    expect(card.className).toContain("min-w-0");
  });

  it("says No amount instead of a bare currency code", () => {
    state.data = { items: [request({ amount_cents: null })], waiting: 1, total: 1 };
    open();
    expect(screen.getByText("No amount")).toBeInTheDocument();
    expect(screen.queryByText("USD")).toBeNull();
  });

  it("labels the filter and shows its value", () => {
    open();
    expect(screen.getAllByText("Show").length).toBeGreaterThan(0);
    expect(screen.getByRole("radiogroup", { name: "Show" })).toBeInTheDocument();
    expect(screen.getByRole("radio", { name: "Waiting (1)" })).toHaveAttribute("aria-checked", "true");
    fireEvent.click(screen.getByRole("radio", { name: "All" }));
    expect(screen.getByRole("radio", { name: "All" })).toHaveAttribute("aria-checked", "true");
  });

  it("keeps long text wrapping and the files list breaking long names, with no fixed widths", () => {
    state.data = { items: [request({ purpose: "A very long purpose ".repeat(20), documents: [{ id: "d9", kind: "quote", filename: "x".repeat(120) + ".pdf", url: "https://example.test/f", created_at: "2026-11-09T10:00:00Z", archived: false }] })], waiting: 1, total: 1 };
    const { container } = open();
    expect(screen.getByRole("list", { name: "Event files" }).querySelector("li")?.className).toContain("break-all");
    expect(container.innerHTML).not.toMatch(/\bw-(64|72|80|96)\b|w-\[\d+px\]/);
  });

  it("explains an empty All list and an empty Waiting list differently", () => {
    state.data = { items: [], waiting: 0, total: 0 };
    open();
    expect(screen.getByText("Nothing is waiting")).toBeInTheDocument();
    expect(screen.getByText(/Choose All/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("radio", { name: "All" }));
    expect(screen.getByText("No approval requests yet")).toBeInTheDocument();
  });

  it("shows an error with Try again", () => {
    state.error = true;
    open();
    expect(screen.getByText("Approvals didn't load")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(state.refetch).toHaveBeenCalled();
  });
});

describe("Approvals page: buttons that need a reason", () => {
  it("stays solid, sends nothing when empty, focuses the box, hints, and sends the same payload with a reason", async () => {
    state.data = { items: [request({ can_decide: true })], waiting: 1, total: 1 };
    open();
    const no = screen.getByRole("button", { name: "No go" });
    expect(no).not.toBeDisabled();
    fireEvent.click(no);
    expect(state.decide).not.toHaveBeenCalled();
    expect(screen.getByRole("alert")).toHaveTextContent("Add a reason to use this");
    expect(document.activeElement).toBe(screen.getByLabelText("Reason"));
    fireEvent.change(screen.getByLabelText("Reason"), { target: { value: "Over budget" } });
    expect(screen.queryByRole("alert")).toBeNull();
    fireEvent.click(no);
    await waitFor(() => expect(state.decide).toHaveBeenCalledWith("a1", { decision: "no_go", reason: "Over budget" }));
  });

  it("gives non-deciders no answer buttons", () => {
    open();
    expect(screen.queryByRole("button", { name: "No go" })).toBeNull();
  });
});
