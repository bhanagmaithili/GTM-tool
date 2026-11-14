import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { DraftStep } from "./stepCopy";
import { AiPieceCount, ViewVariables, WriteWithAi } from "./WriteWithAi";

const api = vi.hoisted(() => ({ state: vi.fn(), write: vi.fn(), read: vi.fn() }));
vi.mock("@/shared/api/generated/sequences/sequences", () => ({ useGetTemplateWriter: api.state, writeTemplate: api.write, readWrittenTemplate: api.read }));

const variables = [
  { key: "first_name", label: "First name", fills: "the prospect's first name" },
  { key: "company", label: "Company", fills: "the prospect's company" },
];
const on = { data: { ready: true, why_not: null, variables, when_blank: "If a variable is blank for someone, their message is held for you to fix. It is never sent with a gap." } };
const email = { key: "k1", kind: "email", ai_draft: true, goal: "Say hello" } as DraftStep;
const WORDS = "A short second follow-up for ops leaders who went quiet.";

function show(step: DraftStep, onChange = vi.fn(), inThread = false) {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <WriteWithAi sequenceId="s1" step={step} number={2} inThread={inThread} onChange={onChange} />
    </QueryClientProvider>,
  );
  return onChange;
}
async function describeIt() {
  fireEvent.click(screen.getByRole("button", { name: /Write with AI/ }));
  fireEvent.change(screen.getByLabelText("Describe the template you want"), { target: { value: WORDS } });
  fireEvent.click(screen.getByRole("button", { name: /Write it/ }));
}

describe("Write with AI in the step editor", () => {
  beforeEach(() => {
    Object.values(api).forEach((mock) => mock.mockReset());
    api.state.mockReturnValue(on);
  });

  it("isn't offered until the template writer is switched on", () => {
    api.state.mockReturnValue({ data: { ...on.data, ready: false, why_not: "The template writer is switched off." } });
    show(email);
    expect(screen.queryByRole("button", { name: /Write with AI/ })).toBeNull();
  });

  it("needs a description before it asks, and asks for this step's channel and place", async () => {
    api.write.mockResolvedValue({ id: "t1", channel: "email", status: "writing", asked_at: "2026-11-14T10:00:00Z" });
    show(email);
    fireEvent.click(screen.getByRole("button", { name: /Write with AI/ }));
    expect(screen.getByRole("button", { name: /Write it/ })).toBeDisabled();
    fireEvent.change(screen.getByLabelText("Describe the template you want"), { target: { value: WORDS } });
    fireEvent.click(screen.getByRole("button", { name: /Write it/ }));
    await waitFor(() => expect(api.write).toHaveBeenCalledWith("s1", { channel: "email", description: WORDS, step_number: 2, in_thread: false }));
    expect(await screen.findByText(/Writing it/)).toBeTruthy();
  });

  it("shows what was written and only changes the step on Convert to template", async () => {
    api.write.mockResolvedValue({ id: "t1", channel: "email", status: "written", subject: "Still on your list, {{first_name}}?", body: "Hi {{first_name}}, is {{company}} still looking at this?", asked_at: "2026-11-14T10:00:00Z" });
    const onChange = show(email);
    await describeIt();
    expect(await screen.findByText("Hi {{first_name}}, is {{company}} still looking at this?")).toBeTruthy();
    expect(onChange).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Convert to template" }));
    expect(onChange).toHaveBeenCalledWith({ ai_draft: false, subject: "Still on your list, {{first_name}}?", body: "Hi {{first_name}}, is {{company}} still looking at this?" });
  });

  it("leaves the step alone on Discard", async () => {
    api.write.mockResolvedValue({ id: "t1", channel: "email", status: "written", subject: null, body: "Hi {{first_name}}.", asked_at: "2026-11-14T10:00:00Z" });
    const onChange = show(email);
    await describeIt();
    fireEvent.click(await screen.findByRole("button", { name: "Discard" }));
    expect(onChange).not.toHaveBeenCalled();
    expect(screen.getByRole("button", { name: /Write with AI/ })).toBeTruthy();
  });

  it("puts a LinkedIn message into the note, and keeps a threaded email's subject out of it", async () => {
    api.write.mockResolvedValue({ id: "t2", channel: "linkedin_message", status: "written", subject: null, body: "Hi {{first_name}}, thanks for connecting.", asked_at: "2026-11-14T10:00:00Z" });
    const onChange = show({ key: "k2", kind: "linkedin", linkedin_category: "dm", ai_draft: true } as DraftStep);
    await describeIt();
    await waitFor(() => expect(api.write).toHaveBeenCalledWith("s1", expect.objectContaining({ channel: "linkedin_message", in_thread: false })));
    fireEvent.click(await screen.findByRole("button", { name: "Convert to template" }));
    expect(onChange).toHaveBeenCalledWith({ ai_draft: false, notes: "Hi {{first_name}}, thanks for connecting." });
  });

  it("says why when the writer's answer wasn't a usable template", async () => {
    api.write.mockResolvedValue({ id: "t1", channel: "email", status: "failed", note: "It left a gap to fill by hand: [First name].", asked_at: "2026-11-14T10:00:00Z" });
    show(email);
    await describeIt();
    expect(await screen.findByText("It left a gap to fill by hand: [First name].")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Convert to template" })).toBeNull();
    expect(screen.getByRole("button", { name: /Write again/ })).toBeTruthy();
  });

  it("a decline says what is missing, with a box to add it and ask again", async () => {
    api.write.mockResolvedValueOnce({ id: "t1", channel: "email", status: "declined", note: "What Beacon helps teams do.", asked_at: "2026-11-14T10:00:00Z" });
    api.write.mockResolvedValueOnce({ id: "t2", channel: "email", status: "written", subject: "Hello", body: "Hi {{first_name}}.", note: "It has no research on each person: a template is the same for everyone.", asked_at: "2026-11-14T10:01:00Z" });
    show(email);
    await describeIt();
    expect(await screen.findByText("What Beacon helps teams do.")).toBeTruthy();
    expect(screen.queryByText(/Please provide/)).toBeNull();
    fireEvent.change(screen.getByLabelText("Add what's missing"), { target: { value: "Beacon cuts implementation time." } });
    fireEvent.click(screen.getByRole("button", { name: /Ask again/ }));
    await waitFor(() => expect(api.write).toHaveBeenLastCalledWith("s1", expect.objectContaining({ description: `${WORDS}\n\nBeacon cuts implementation time.` })));
    // What the writer says beside a template it did write is shown under it.
    expect(await screen.findByText(/It has no research on each person/)).toBeTruthy();
    expect(screen.getByRole("button", { name: "Convert to template" })).toBeTruthy();
  });

  it("says which parts are written per person and which are fixed", async () => {
    api.write.mockResolvedValue({ id: "t1", channel: "email", status: "written", subject: "Hello", body: "Hi {{first_name}}, {{ai: one sentence of research on their company or role}} We cut go-live time in half.", asked_at: "2026-11-14T10:00:00Z" });
    const onChange = show(email);
    await describeIt();
    expect(await screen.findByText("one sentence of research on their company or role")).toBeTruthy();
    expect(screen.getByText(/Everything else is fixed/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Convert to template" }));
    expect(onChange).toHaveBeenCalledWith(expect.objectContaining({ body: expect.stringContaining("{{ai: one sentence of research") }));
  });

  it("counts a step's AI pieces and warns while they are switched off", () => {
    const step = { key: "k3", kind: "email", ai_draft: false, body: "Hi {{first_name}}, {{ai: one sentence about their recent work}} Worth a call?" } as DraftStep;
    api.state.mockReturnValue({ data: { ...on.data, pieces_ready: false } });
    const { rerender } = render(<AiPieceCount step={step} />);
    expect(screen.getByText(/1 AI piece: written for each person/)).toBeTruthy();
    expect(screen.getByText(/aren't switched on yet/)).toBeTruthy();
    api.state.mockReturnValue({ data: { ...on.data, pieces_ready: true } });
    rerender(<AiPieceCount step={step} />);
    expect(screen.queryByText(/aren't switched on yet/)).toBeNull();
    rerender(<AiPieceCount step={{ ...step, body: "Hi {{first_name}}." } as DraftStep} />);
    expect(screen.queryByText(/AI piece/)).toBeNull();
  });

  it("View variables opens a small pop-up with what each one fills and what happens when blank", async () => {
    render(<ViewVariables />);
    expect(screen.queryByText("the prospect's company")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "View variables" }));
    expect(await screen.findByText("{{company}}")).toBeTruthy();
    expect(screen.getByText("the prospect's company")).toBeTruthy();
    expect(screen.getByText(/never sent with a gap/)).toBeTruthy();
  });
});
