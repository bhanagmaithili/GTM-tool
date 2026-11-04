import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { AccountContacts, BacklogContact, BacklogRow, ThinAccount } from "@/shared/api/generated/model";
import { TooltipProvider } from "@/shared/ui";
import { ContactsCell, ThinAccountsCard } from "./BacklogContacts";
import { ContactsReview } from "./ContactsReview";

const api = vi.hoisted(() => ({ data: null as unknown, review: vi.fn(), add: vi.fn(), find: vi.fn(), refetch: vi.fn(), set: vi.fn() }));

vi.mock("@tanstack/react-query", async (load) => ({ ...(await load<object>()), useQueryClient: () => ({ setQueryData: api.set, invalidateQueries: vi.fn() }) }));
vi.mock("./useRefreshSourcing", () => ({ useRefreshSourcing: () => vi.fn() }));
vi.mock("@/shared/api/generated/sourcing/sourcing", () => ({
  useGetBacklogContacts: () => ({ data: api.data, isLoading: false, refetch: api.refetch }),
  getGetBacklogContactsQueryKey: (id: string) => ["contacts", id],
  reviewBacklogContact: api.review,
  addBacklogContact: api.add,
  findBacklogContacts: api.find,
}));

const contact = (fields: Partial<BacklogContact> = {}): BacklogContact => ({
  id: "c1", name: "Dana Lee", title: "VP Implementation", email: "dana@acme.com", email_grade: "A", email_status: "valid", email_sendable: true, phone: "+15550100", phone_type: "mobile", phone_status: "unknown", linkedin_url: "https://linkedin.com/in/dana", timezone: "America/Chicago",
  buying_role: "champion", persona_match: "core", prospect_status: "ready", rank: 1, why_this_person: "Runs implementation", evidence_url: "https://example.org/dana", role_verified_at: null, do_not_contact: false, conflicts: [], ...fields,
}); // prettier-ignore

const view = (fields: Partial<AccountContacts> = {}): AccountContacts => ({ state: "done", error: null, ready: 1, pending: 0, thin: false, missing: [], notes: null, prospected_at: "2026-10-30T10:00:00Z", contacts: [contact()], ...fields });

function show() {
  render(
    <TooltipProvider>
      <ContactsReview accountId="a1" />
    </TooltipProvider>,
  );
}

describe("Contacts on a backlog account", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    api.data = view();
    api.review.mockResolvedValue(view());
    api.add.mockResolvedValue(view());
    api.find.mockResolvedValue({ queued: true, detail: "Finding contacts. It starts within a minute." });
  });

  it("shows why someone was found, with the evidence", () => {
    show();
    expect(screen.getByText(/Runs implementation/)).toBeTruthy();
    expect(screen.getByRole("link", { name: "Evidence" }).getAttribute("href")).toBe("https://example.org/dana");
    expect(screen.getByText("Ready for a rep")).toBeTruthy();
  });

  it("approves and rejects someone waiting for review", async () => {
    api.data = view({ ready: 0, pending: 1, thin: true, missing: ["a champion"], contacts: [contact({ prospect_status: "pending_review", persona_match: "adjacent" })] });
    show();
    expect(screen.getByText(/Needs a champion/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Approve" }));
    await waitFor(() => expect(api.review).toHaveBeenCalledWith("a1", "c1", { decision: "approve" }));
    fireEvent.click(screen.getByRole("button", { name: "Reject" }));
    fireEvent.change(screen.getByLabelText("Why reject Dana Lee"), { target: { value: "Wrong team" } });
    fireEvent.click(screen.getByRole("button", { name: "Reject" }));
    await waitFor(() => expect(api.review).toHaveBeenCalledWith("a1", "c1", { decision: "reject", reason: "Wrong team" }));
  });

  it("changes a buying role", async () => {
    show();
    fireEvent.change(screen.getByLabelText("Buying role for Dana Lee"), { target: { value: "economic_buyer" } });
    await waitFor(() => expect(api.review).toHaveBeenCalledWith("a1", "c1", { buying_role: "economic_buyer" }));
  });

  it("marks an email that can't be sent to, and one that bounced", () => {
    api.data = view({ contacts: [contact({ email_grade: "C", email_sendable: false, email_status: "unknown" }), contact({ id: "c2", name: "Bo Nce", email_sendable: false, email_status: "bounced" })] });
    show();
    expect(screen.getByText("Do not send")).toBeTruthy();
    expect(screen.getByText("Bounced")).toBeTruthy();
    expect(screen.getByText("Grade C")).toBeTruthy();
  });

  it("flags where Studio disagrees with something a person set", () => {
    api.data = view({ contacts: [contact({ conflicts: [{ field: "title", ours: "SVP", studio: "Director" }] })] });
    show();
    expect(screen.getByText("Check")).toBeTruthy();
  });

  it("offers nothing to change on someone who said no", () => {
    api.data = view({ contacts: [contact({ do_not_contact: true, prospect_status: "suppressed" })] });
    show();
    expect(screen.getByText("Do not contact")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Approve" })).toBeNull();
    expect(screen.queryByLabelText("Buying role for Dana Lee")).toBeNull();
  });

  it("adds someone by their LinkedIn address", async () => {
    show();
    fireEvent.click(screen.getByRole("button", { name: /Add contact/ }));
    const add = screen.getByRole("button", { name: "Add" }) as HTMLButtonElement;
    expect(add.disabled).toBe(true);
    fireEvent.change(screen.getByLabelText("LinkedIn profile"), { target: { value: " https://linkedin.com/in/jane " } });
    fireEvent.click(add);
    await waitFor(() => expect(api.add).toHaveBeenCalledWith("a1", { linkedin_url: "https://linkedin.com/in/jane" }));
  });

  it("finds contacts for an account that hasn't been prospected, and says so", async () => {
    api.data = view({ state: "waiting", ready: 0, prospected_at: null, contacts: [] });
    show();
    expect(screen.getByText(/hasn't run on this account/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /Find contacts/ }));
    await waitFor(() => expect(api.find).toHaveBeenCalledWith("a1"));
  });

  it("can't ask twice while it's finding, and shows what went wrong", () => {
    api.data = view({ state: "finding", contacts: [] });
    show();
    expect((screen.getByRole("button", { name: /Check again/ }) as HTMLButtonElement).disabled).toBe(true);
  });

  it("shows why a run didn't finish", () => {
    api.data = view({ state: "failed", error: "Studio isn't connected", contacts: [] });
    show();
    expect(screen.getByText("Studio isn't connected")).toBeTruthy();
    expect(screen.getByText("Didn't finish")).toBeTruthy();
  });
});

describe("Contacts in the backlog list", () => {
  const row = (fields: Partial<BacklogRow>) => ({ contacts_ready: 0, contacts_pending: 0, contacts_thin: false, contacts_state: "waiting", ...fields }) as BacklogRow;

  it("reads what state an account's people are in", () => {
    const { rerender } = render(<ContactsCell row={row({})} />);
    expect(screen.getByText("—")).toBeTruthy();
    rerender(<ContactsCell row={row({ contacts_state: "finding" })} />);
    expect(screen.getByText("Finding…")).toBeTruthy();
    rerender(<ContactsCell row={row({ contacts_state: "failed" })} />);
    expect(screen.getByText("Failed")).toBeTruthy();
    rerender(<ContactsCell row={row({ contacts_state: "done", contacts_ready: 2, contacts_pending: 1, contacts_thin: true })} />);
    expect(screen.getByText("2 ready")).toBeTruthy();
    expect(screen.getByText("1 prospect needs your review")).toBeTruthy();
    expect(screen.getByText("Thin")).toBeTruthy();
  });

  it("lists thin accounts and opens one", () => {
    const open = vi.fn();
    const item: ThinAccount = { id: "a1", company_name: "Acme", domain: "acme.com", ready: 1, pending: 2, missing: ["a champion", "2 more ready contacts"] };
    render(<ThinAccountsCard items={[item]} onOpen={open} />);
    expect(screen.getByText(/1 ready, 2 to review\. Needs a champion, 2 more ready contacts\./)).toBeTruthy();
    fireEvent.click(within(screen.getByRole("listitem")).getByRole("button", { name: "Review contacts" }));
    expect(open).toHaveBeenCalledWith("a1");
  });

  it("shows nothing when no account's thin", () => {
    const { container } = render(<ThinAccountsCard items={[]} onOpen={vi.fn()} />);
    expect(container.firstChild).toBeNull();
  });
});
