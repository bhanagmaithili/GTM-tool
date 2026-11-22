import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { BrevoSenderRow } from "./BrevoSenderRow";

const h = vi.hoisted(() => ({ sender: { data: { name: "", email: "", set: false }, isPending: false, isError: false } as Record<string, unknown>, save: vi.fn() }));
vi.mock("@/shared/api/generated/marketing-workflows/marketing-workflows", () => ({
  getWorkflowBrevoSenderQueryKey: () => ["brevo"],
  useWorkflowBrevoSender: () => h.sender,
  useWorkflowSaveBrevoSender: () => ({ mutate: h.save, isPending: false }),
}));

const wrap = () => render(<QueryClientProvider client={new QueryClient()}><BrevoSenderRow /></QueryClientProvider>);

describe("BrevoSenderRow", () => {
  beforeEach(() => { h.save.mockReset(); h.sender = { data: { name: "", email: "", set: false }, isPending: false, isError: false }; });
  it("says it is not set, validates the two fields and saves them", async () => {
    wrap();
    expect(document.body.textContent).toContain("Not set yet");
    const save = screen.getByRole("button", { name: "Save sender" }) as HTMLButtonElement;
    expect(save.disabled).toBe(true);
    await userEvent.type(screen.getByLabelText("Sender name"), "Beacon News");
    await userEvent.type(screen.getByLabelText("Sender email"), "nope");
    expect(save.disabled).toBe(true);
    expect(screen.getByRole("alert").textContent).toContain("name@company.com");
    await userEvent.clear(screen.getByLabelText("Sender email"));
    await userEvent.type(screen.getByLabelText("Sender email"), "news@beacon.li");
    expect(save.disabled).toBe(false);
    await userEvent.click(save);
    expect(h.save.mock.calls[0][0]).toEqual({ data: { name: "Beacon News", email: "news@beacon.li" } });
  });
  it("shows nothing for someone who is not an admin", () => {
    h.sender = { data: undefined, isPending: false, isError: true };
    wrap();
    expect(screen.queryByLabelText("Sender name")).toBeNull();
  });
});
