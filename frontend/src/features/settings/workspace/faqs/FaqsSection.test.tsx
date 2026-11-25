import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, useLocation } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { FaqPage, MeRead } from "@/shared/api/generated/model";
import { FaqsSection } from "./FaqsSection";

const api = vi.hoisted(() => ({ data: null as unknown, add: vi.fn(), accept: vi.fn(), dismiss: vi.fn(), merge: vi.fn(), restore: vi.fn() }));

vi.mock("@tanstack/react-query", async (load) => ({ ...(await load<object>()), useQueryClient: () => ({ setQueryData: vi.fn() }) }));
vi.mock("@/shared/api/generated/faqs/faqs", () => ({
  useGetFaqs: () => ({ data: api.data, isLoading: false, error: null }),
  getGetFaqsQueryKey: () => ["faqs"],
  addFaq: api.add,
  editFaq: vi.fn(),
  archiveFaq: vi.fn(),
  acceptSuggestion: api.accept,
  dismissSuggestion: api.dismiss,
  mergeSuggestion: api.merge,
  restoreSuggestion: api.restore,
}));

const page = (fields: Partial<FaqPage> = {}): FaqPage => ({
  can_edit: true,
  faqs: [{ id: "f1", question: "Does Beacon support single sign on?", answer: "Yes.", product_area: "security", motion: null, persona: null, workspace: "both", approved_by: "Annie", use_count: 3, updated_at: "2026-11-06T10:00:00Z" }],
  suggestions: [{ id: "s1", question: "How long is onboarding?", proposed_answer: "About six weeks.", rep_answers: ["About six weeks, depending on scope."], review_for: [], asked_count: 3, workspace: "sales", created_at: "2026-11-06T10:00:00Z" }],
  ...fields,
}); // prettier-ignore

function Where() {
  return <span data-testid="where">{useLocation().search}</span>;
}
const open = (url = "/settings/faqs") =>
  render(
    <MemoryRouter initialEntries={[url]}>
      <FaqsSection canEdit me={{} as MeRead} />
      <Where />
    </MemoryRouter>,
  );

describe("Settings: FAQs", () => {
  beforeEach(() => {
    for (const mock of [api.add, api.accept, api.dismiss, api.merge, api.restore]) mock.mockReset().mockResolvedValue(page());
    api.data = page();
  });

  it("lists the approved FAQs with their tags, who approved them and how often they were used", () => {
    open();
    expect(screen.getByText("Does Beacon support single sign on?")).toBeTruthy();
    expect(screen.getByText(/security · Both · used 3 times · approved by Annie/)).toBeTruthy();
  });

  it("adds an FAQ with its tags", async () => {
    open();
    fireEvent.click(screen.getByRole("button", { name: /Add FAQ/ }));
    fireEvent.change(screen.getByLabelText("Question"), { target: { value: "Is there an API?" } });
    fireEvent.change(screen.getByLabelText("Answer"), { target: { value: "Yes." } });
    fireEvent.change(screen.getByLabelText("Used by"), { target: { value: "partner" } });
    fireEvent.click(screen.getAllByRole("button", { name: "Add FAQ" })[1]);
    await waitFor(() => expect(api.add).toHaveBeenCalledWith(expect.objectContaining({ question: "Is there an API?", workspace: "partner" })));
  });

  it("accepts, merges or rejects a suggestion", async () => {
    open();
    fireEvent.click(screen.getByRole("tab", { name: /Suggestions/ }));
    expect(screen.getByText(/Came up 3 times/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Accept" }));
    await waitFor(() => expect(api.accept).toHaveBeenCalledWith("s1", expect.objectContaining({ question: "How long is onboarding?", answer: "About six weeks." })));
    fireEvent.click(screen.getByRole("button", { name: "Ignore" }));
    await waitFor(() => expect(api.dismiss).toHaveBeenCalledWith("s1"));
    fireEvent.click(screen.getByRole("button", { name: "Merge into an FAQ" }));
    fireEvent.click(screen.getByRole("button", { name: "Merge" }));
    await waitFor(() => expect(api.merge).toHaveBeenCalledWith("s1", expect.objectContaining({ faq_id: "f1" })));
  });

  it("a risky suggestion can't be accepted in one click and shows why", () => {
    api.data = page({ suggestions: [{ id: "s2", question: "Do you offer discounts?", proposed_answer: "Pricing is per seat.", rep_answers: [], review_for: ["price"], asked_count: 2, workspace: "sales", created_at: "2026-11-06T10:00:00Z" }] });
    open();
    fireEvent.click(screen.getByRole("tab", { name: /Suggestions/ }));
    expect(screen.getByText(/mentions price/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Accept" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Check and accept" }));
    expect((screen.getByRole("button", { name: "Accept" }) as HTMLButtonElement).disabled).toBe(true);
  });

  it("someone who can't edit sees the approved list only", () => {
    api.data = page({ can_edit: false, suggestions: [] });
    open();
    expect(screen.queryByRole("tab", { name: /Suggestions/ })).toBeNull();
    expect(screen.queryByRole("button", { name: /Add FAQ/ })).toBeNull();
  });

  it("opens on the Suggestions tab from ?tab=suggestions, and writes the tab to the address when it changes", () => {
    open("/settings/faqs?tab=suggestions");
    expect(screen.getByText(/Came up 3 times/)).toBeTruthy();
    fireEvent.click(screen.getByRole("tab", { name: /Approved FAQs/ }));
    expect(screen.getByTestId("where").textContent).toBe("");
    fireEvent.click(screen.getByRole("tab", { name: /Suggestions/ }));
    expect(screen.getByTestId("where").textContent).toBe("?tab=suggestions");
  });

  it("an unknown tab in the address falls back to Approved FAQs", () => {
    open("/settings/faqs?tab=nonsense");
    expect(screen.getByText("Does Beacon support single sign on?")).toBeTruthy();
  });

  it("the Suggestions tab says when the daily check last ran and what it found", () => {
    api.data = page({ last_checked: { on: "2026-11-19", found: 0 } });
    open("/settings/faqs?tab=suggestions");
    expect(screen.getByTestId("faqs-last-checked").textContent).toMatch(/Last checked 2026-11-19: found 0 new suggestions/);
  });

  it("the note says the check failed, and why, instead of found 0", () => {
    api.data = page({ last_checked: { on: "2026-11-19", found: 0, error: "TimeoutError: query took too long" } });
    open("/settings/faqs?tab=suggestions");
    const note = screen.getByTestId("faqs-last-checked").textContent ?? "";
    expect(note).toMatch(/Last checked 2026-11-19: failed \(TimeoutError: query took too long\)/);
    expect(note).not.toMatch(/found 0/);
  });

  it("says plainly when the daily check has never run", () => {
    open("/settings/faqs?tab=suggestions");
    expect(screen.getByTestId("faqs-last-checked").textContent).toMatch(/has not run yet/);
  });

  it("the note says what each source found, and why one failed", () => {
    api.data = page({ last_checked: { on: "2026-11-19", found: 2, sources: [{ source: "email", found: 2, error: null }, { source: "meetings", found: 0, error: "RuntimeError: unreadable" }] } });
    open("/settings/faqs?tab=suggestions");
    expect(screen.getByTestId("faqs-last-checked").textContent).toMatch(/Last checked 2026-11-19: email 2, meetings failed \(RuntimeError: unreadable\)/);
  });

  it("the note says how many calls were cut at the cap", () => {
    api.data = page({ last_checked: { on: "2026-11-19", found: 1, sources: [{ source: "email", found: 0, error: null }, { source: "meetings", found: 1, error: null, cut: 3, calls: 9, no_turns: 1 }] } });
    open("/settings/faqs?tab=suggestions");
    expect(screen.getByTestId("faqs-last-checked").textContent).toMatch(/meetings 1 \(9 calls; 3 still cut; 1 had no turns\)/);
  });

  it("the note says where each call's text came from, what was cut and replaced, and the model's method", () => {
    const meetings = { source: "meetings", found: 2, error: null, calls: 9, notes_text: 6, tldv: 3, cut_at_cap: 2, cut: 1, no_turns: 1, partner_calls: 2, method: "model", note: "model: Sonnet 5.5, 2 calls, ~$0.0030 today" };
    api.data = page({ last_checked: { on: "2026-11-20", found: 2, sources: [{ source: "email", found: 0, error: null }, meetings] } });
    open("/settings/faqs?tab=suggestions");
    expect(screen.getByTestId("faqs-last-checked").textContent).toMatch(
      /Last checked 2026-11-20: email 0, meetings 2 \(9 calls: notes_text 6, tl;dv 3; 2 cut at the cap and replaced by tl;dv; 1 still cut; 1 had no turns; 2 Partnerships; model: Sonnet 5.5, 2 calls, ~\$0.0030 today\)\./,
    );
  });

  it("the model's note (calls, spend today, cap) shows beside the meetings count", () => {
    api.data = page({ last_checked: { on: "2026-11-20", found: 1, sources: [{ source: "meetings", found: 1, error: null, method: "model", note: "model: 2 calls, ~$0.0030 today, cap reached ($0.50 a day)" }] } });
    open("/settings/faqs?tab=suggestions");
    expect(screen.getByTestId("faqs-last-checked").textContent).toMatch(/meetings 1 \(model: 2 calls, ~\$0.0030 today, cap reached/);
  });

  it("a suggestion asked in one call says so", () => {
    const base = { proposed_answer: "Yes.", rep_answers: [], review_for: [], asked_count: 1, workspace: "sales" as const, created_at: "2026-11-06T10:00:00Z", kind: "Meeting", source_at: "2026-11-03T10:00:00Z" };
    api.data = page({ suggestions: [{ id: "a", question: "From a call?", added_via: "single_call", ...base }] });
    open("/settings/faqs?tab=suggestions");
    expect(screen.getByTestId("suggestion-source").textContent).toMatch(/^Source: Meeting, 3 Nov( \d{4})?\. Suggested 6 Nov( \d{4})?\. Asked in one call only\.$/);
  });

  it("each suggestion says whether it came from a meeting or an email, and the day, as a kind and a date", () => {
    const base = { proposed_answer: "Yes.", rep_answers: [], review_for: [], asked_count: 2, workspace: "sales" as const, created_at: "2026-11-13T10:00:00Z" };
    api.data = page({ suggestions: [{ id: "a", question: "From a call?", added_via: "meeting", kind: "Meeting", source_at: "2026-11-10T10:00:00Z", ...base }, { id: "b", question: "From a reply?", kind: "Email reply", source_at: "2026-11-12T10:00:00Z", ...base }] });
    open("/settings/faqs?tab=suggestions");
    const notes = screen.getAllByTestId("suggestion-source").map((node) => node.textContent ?? "");
    expect(notes[0]).toMatch(/^Source: Meeting, 10 Nov( \d{4})?\. Suggested 13 Nov( \d{4})?\.$/);
    expect(notes[1]).toMatch(/^Source: Email reply, 12 Nov( \d{4})?\. Suggested 13 Nov( \d{4})?\.$/);
    expect(notes.join(" ")).not.toMatch(/Globex|@|http/); // a kind and a date: never a company, a person or a link
  });

  it("a suggestion from a Partnerships call or reply says so", () => {
    const base = { proposed_answer: "Yes.", rep_answers: [], review_for: [], asked_count: 2, workspace: "both" as const, created_at: "2026-11-06T10:00:00Z", source_at: "2026-11-05T10:00:00Z" };
    api.data = page({ suggestions: [{ id: "a", question: "From a call?", added_via: "meeting_partner", kind: "Meeting", ...base }, { id: "b", question: "From a reply?", added_via: "email_partner", kind: "Email reply", ...base }] });
    open("/settings/faqs?tab=suggestions");
    const notes = screen.getAllByTestId("suggestion-source").map((node) => node.textContent ?? "");
    expect(notes[0]).toMatch(/^Source: Meeting, 5 Nov( \d{4})? \(Partnerships\)\./);
    expect(notes[1]).toMatch(/^Source: Email reply, 5 Nov( \d{4})? \(Partnerships\)\./);
  });

  it("a suggestion found in Sales and Partnerships calls together says so", () => {
    const base = { proposed_answer: "Yes.", rep_answers: [], review_for: [], asked_count: 2, workspace: "both" as const, created_at: "2026-11-06T10:00:00Z", kind: "Meeting", source_at: "2026-11-05T10:00:00Z" };
    api.data = page({ suggestions: [{ id: "a", question: "From calls?", added_via: "meeting_mixed", ...base }] });
    open("/settings/faqs?tab=suggestions");
    expect(screen.getByTestId("suggestion-source").textContent).toMatch(/^Source: Meeting, 5 Nov( \d{4})? \(Sales and Partnerships\)\./);
  });

  it("each approved FAQ says how it got in: its source as a kind and a date, when it was suggested, and when it was accepted and by whom", () => {
    const faq = page().faqs[0];
    api.data = page({
      faqs: [
        { ...faq, history: [{ how: "accepted", kind: "Email reply", source_at: "2026-11-12T10:00:00Z", suggested_at: "2026-11-13T10:00:00Z", decided_at: "2026-11-14T10:00:00Z", by: "Annie Gupta" }] },
        { ...faq, id: "f2", question: "Is there an API?", history: [{ how: "added", kind: "Added by hand", decided_at: "2026-11-09T10:00:00Z", by: "Rakesh Vaddadi" }] },
        { ...faq, id: "f3", question: "Which models?", history: [{ how: "accepted", kind: "Meeting", source_at: "2026-11-01T10:00:00Z", suggested_at: "2026-11-02T10:00:00Z", decided_at: "2026-11-03T10:00:00Z", by: "Annie Gupta" }, { how: "merged", kind: "Email reply", source_at: "2026-11-05T10:00:00Z", suggested_at: "2026-11-06T10:00:00Z", decided_at: "2026-11-07T10:00:00Z", by: "John Demko" }] },
      ],
    });
    open();
    const notes = screen.getAllByTestId("faq-history").map((node) => node.textContent ?? "");
    expect(notes[0]).toMatch(/^Source: Email reply, 12 Nov( \d{4})?\. Suggested 13 Nov( \d{4})?\. Accepted 14 Nov( \d{4})? by Annie Gupta\.$/);
    expect(notes[1]).toMatch(/^Added by hand\. Added 9 Nov( \d{4})? by Rakesh Vaddadi\.$/);
    expect(notes[2]).toMatch(/^Source: Meeting, 1 Nov.* Accepted 3 Nov.* by Annie Gupta\.$/);
    expect(notes[3]).toMatch(/^Source: Email reply, 5 Nov.* Merged 7 Nov.* by John Demko\.$/);
  });

  it("the Ignored tab lists what was ignored with where it came from and who ignored it when, and Put back restores it", async () => {
    api.data = page({
      ignored: [{ id: "i1", question: "Do you do SOC 2?", proposed_answer: "Yes, we are SOC 2 compliant.", asked_count: 2, workspace: "sales", kind: "Email reply", source_at: "2026-11-10T10:00:00Z", suggested_at: "2026-11-11T10:00:00Z", ignored_at: "2026-11-12T10:00:00Z", ignored_by: "Annie Gupta" }],
    });
    open("/settings/faqs");
    expect(screen.getByRole("tab", { name: /Ignored \(1\)/ })).toBeTruthy();
    fireEvent.click(screen.getByRole("tab", { name: /Ignored/ }));
    expect(screen.getByTestId("where").textContent).toBe("?tab=ignored");
    expect(screen.getByText("Do you do SOC 2?")).toBeTruthy();
    expect(screen.getByTestId("ignored-note").textContent).toMatch(/^Email reply, 10 Nov.*\. Suggested 11 Nov.*\. Ignored 12 Nov.* by Annie Gupta\.$/);
    fireEvent.click(screen.getByRole("button", { name: "Put back" }));
    await waitFor(() => expect(api.restore).toHaveBeenCalledWith("i1"));
  });

  it("says plainly when nothing was ignored, opens on Ignored from the address, and hides the tab from someone who can't review", () => {
    const first = open("/settings/faqs?tab=ignored");
    expect(screen.getByText("Nothing has been ignored.")).toBeTruthy();
    first.unmount();
    api.data = page({ can_edit: false, suggestions: [] });
    open();
    expect(screen.queryByRole("tab", { name: /Ignored/ })).toBeNull();
  });
});
