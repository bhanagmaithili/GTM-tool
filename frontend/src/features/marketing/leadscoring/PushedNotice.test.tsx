import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { PushedNotice } from "./PushedNotice";

const show = () => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><PushedNotice leadId="l1" /></QueryClientProvider>);
function serve(state: object) {
  const sent: string[] = [];
  vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    sent.push(`${init?.method ?? "GET"} ${String(input).replace("/api/v2", "")}${init?.body ? ` ${init.body}` : ""}`);
    return new Response(JSON.stringify(state), { status: 200, headers: { "Content-Type": "application/json" } });
  });
  return sent;
}

describe("Pushed by marketing", () => {
  afterEach(() => vi.restoreAllMocks());

  it("says who pushed and why, and the SDR it went to sends it back with a reason", async () => {
    const sent = serve({ pushed: true, reason: "Priority account: On the target list", by: "Avinash", at: "2026-12-07T09:00:00", can_send_back: true });
    show();
    expect(await screen.findByText(/Pushed by marketing/)).toBeTruthy();
    expect(screen.getByText(/Priority account: On the target list/)).toBeTruthy();
    await userEvent.click(screen.getByRole("button", { name: "Send back to marketing" }));
    const buttons = screen.getAllByRole("button", { name: "Send back to marketing" });
    const go = buttons[buttons.length - 1] as HTMLElement;
    expect((go as HTMLButtonElement).disabled).toBe(true);  // a reason is needed
    await userEvent.type(screen.getByLabelText("Why are you sending it back?"), "Not the buyer");
    await userEvent.click(go);
    expect(sent.some((line) => line.startsWith("POST /lead-scoring/leads/l1/send-back") && line.includes("Not the buyer"))).toBe(true);
  });

  it("shows nothing when the person was not pushed, and no button to anyone but the SDR", async () => {
    serve({ pushed: false, reason: null, by: null, at: null, can_send_back: false });
    const { container } = show();
    await new Promise((r) => setTimeout(r, 30));
    expect(container.textContent).toBe("");
    vi.restoreAllMocks();
    serve({ pushed: true, reason: "Engaging with us", by: "Vinay", at: "2026-12-07T09:00:00", can_send_back: false });
    show();
    expect(await screen.findByText(/Engaging with us/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Send back to marketing" })).toBeNull();
  });
});
