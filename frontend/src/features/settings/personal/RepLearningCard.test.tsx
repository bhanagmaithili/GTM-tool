import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { RepLearningView } from "@/shared/api/generated/model";
import { RepLearningCard } from "./RepLearningCard";

const api = vi.hoisted(() => ({ data: null as unknown, answer: vi.fn(), reset: vi.fn(), switchTo: vi.fn() }));

vi.mock("@tanstack/react-query", async (load) => ({ ...(await load<object>()), useQueryClient: () => ({ setQueryData: vi.fn() }) }));
vi.mock("@/shared/api/generated/outreach/outreach", () => ({
  useGetRepLearning: () => ({ data: api.data, isLoading: false, error: null }),
  getGetRepLearningQueryKey: () => ["learning"],
  answerRule: api.answer,
  resetRepLearning: api.reset,
  switchRepLearning: api.switchTo,
}));

const view = (fields: Partial<RepLearningView> = {}): RepLearningView => ({
  user_id: "u1", enabled: true, can_switch: false, edits_kept: 4,
  rules: [{ id: "r1", message_type: "email", text: "You take out em dashes.", evidence: 3, status: "proposed" }], ...fields,
}); // prettier-ignore

describe("Settings: what the CRM learned from your edits", () => {
  beforeEach(() => {
    api.answer.mockReset();
    api.answer.mockResolvedValue(view());
    api.data = view();
  });

  it("shows a new rule as waiting for an OK, and OK turns it on", async () => {
    render(<RepLearningCard />);
    expect(screen.getByText(/Waiting for your OK/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "OK, use it" }));
    await waitFor(() => expect(api.answer).toHaveBeenCalledWith("r1", { status: "active" }));
  });

  it("turns off a rule that's being used", async () => {
    api.data = view({ rules: [{ id: "r1", message_type: "email", text: "You take out em dashes.", evidence: 3, status: "active" }] });
    render(<RepLearningCard />);
    fireEvent.click(screen.getByRole("button", { name: "Turn off" }));
    await waitFor(() => expect(api.answer).toHaveBeenCalledWith("r1", { status: "off" }));
  });

  it("is called My writing style, and a sending pattern says it isn't used when writing", () => {
    api.data = view({ rules: [{ id: "r2", message_type: "all", text: "You usually send on Tue, Wed, mostly between 9 am and 12 pm (UTC).", evidence: 12, status: "proposed" }] });
    render(<RepLearningCard />);
    expect(screen.getByText("My writing style")).toBeTruthy();
    expect(screen.getByText(/When you send\. Seen in 12 messages\. For you to see: it isn't used when writing\./)).toBeTruthy();
  });

  it("only an admin sees the switch for everyone", () => {
    render(<RepLearningCard />);
    expect(screen.queryByRole("switch")).toBeNull();
    api.data = view({ can_switch: true });
    render(<RepLearningCard />);
    expect(screen.getByRole("switch")).toBeTruthy();
  });
});
