import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { EmailReplies } from "./EmailReplies";

const reply = (more = {}) => ({ id: "r1", from_email: "vp@acme.com", subject: "Re: Intro", answered_subject: "Intro", preview: "Sure, does Thursday work?", body: "Sure, does Thursday work?", received_at: "2026-12-03T09:00:00", mailbox_kind: "sdr", owner: "Sam SDR", mine: true, verdict: "real", kind: "reply", label: "meeting", confidence: 70, basis: "Sure, does Thursday work?", labelled_by: "rules", state: "to_sort", reason: null, note: null, lead_id: null, ...more });
const list = (more = {}) => ({ items: [reply()], to_sort_mine: 1, to_sort_all: null, labels_changed: 2, labelled: 40, ...more });
const show = () => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><EmailReplies /></QueryClientProvider>);
function serve(options: { data?: object; rules?: boolean } = {}) {
  const sent: string[] = [];
  vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const url = String(input);
    sent.push(`${init?.method ?? "GET"} ${url.replace("/api/v2", "")}${init?.body ? ` ${init.body}` : ""}`);
    const reply_ = (body: unknown) => new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } });
    if (url.endsWith("/lead-scoring/me")) return reply_({ rules: !!options.rules, not_a_fit: false, push: false, send: false });
    if (url.endsWith("/brevo/token")) return reply_({ token: "s3cret", path: "/api/v2/email-events/brevo" });
    if (init?.method && init.method !== "GET") return reply_(reply({ state: "lead_made" }));
    return reply_(options.data ?? list());
  });
  return sent;
}

describe("Email replies to sort", () => {
  afterEach(() => vi.restoreAllMocks());

  it("shows the reply text, who it answered, the label with its confidence and what it rests on", async () => {
    serve();
    show();
    const row = (await screen.findByText("vp@acme.com")).closest("tr") as HTMLElement;
    expect(within(row).getByText("Answering: Intro")).toBeTruthy();
    expect(within(row).getByText("Rules, 70% sure")).toBeTruthy();
    expect(within(row).getByText(/Label based on/)).toBeTruthy();
    expect(screen.getByText("2 of 40 labels changed by a person")).toBeTruthy();
  });

  it("Make a lead is one click, and Not a lead asks for a reason first", async () => {
    const sent = serve();
    show();
    await userEvent.click(await screen.findByRole("button", { name: "Make a lead" }));
    expect(sent).toContain("POST /email-replies/r1/make-lead");
    await userEvent.click(screen.getByRole("button", { name: "Not a lead" }));
    const confirm = screen.getAllByRole("button", { name: "Not a lead" })[0];
    expect((confirm as HTMLButtonElement).disabled).toBe(true);
    await userEvent.type(screen.getByLabelText("Why is it not a lead?"), "Vendor pitch");
    await userEvent.click(screen.getAllByRole("button", { name: "Not a lead" })[0]);
    expect(sent).toContain('POST /email-replies/r1/not-lead {"reason":"Vendor pitch"}');
  });

  it("changing the label sends the new label", async () => {
    const sent = serve();
    show();
    await userEvent.selectOptions(await screen.findByLabelText("Label for vp@acme.com"), "not_now");
    expect(sent).toContain('PUT /email-replies/r1/label {"label":"not_now"}');
  });

  it("offers Everyone only to someone who can see it, and the Brevo secret only to a marketing admin", async () => {
    serve({ data: list({ to_sort_all: 3 }), rules: true });
    show();
    expect(await screen.findByRole("button", { name: "Everyone 3" })).toBeTruthy();
    await userEvent.click(await screen.findByRole("button", { name: "Make a new secret" }));
    expect((await screen.findByText(/token=s3cret/)).textContent).toContain("/api/v2/email-events/brevo?token=s3cret");
  });

  it("an owner with no admin rights sees no Everyone tab and no Brevo card; an empty list says what lands here", async () => {
    serve({ data: list({ items: [], to_sort_mine: 0 }) });
    show();
    expect(await screen.findByText("No replies to sort")).toBeTruthy();
    expect(screen.queryByRole("button", { name: /Everyone/ })).toBeNull();
    expect(screen.queryByText("Brevo webhook (mass emails)")).toBeNull();
  });
});
