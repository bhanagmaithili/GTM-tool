import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { WritingRulesView } from "@/shared/api/generated/model";
import { WritingRulesCard } from "./WritingRulesCard";

const api = vi.hoisted(() => ({ data: null as unknown, save: vi.fn() }));

vi.mock("@tanstack/react-query", async (load) => ({ ...(await load<object>()), useQueryClient: () => ({ setQueryData: vi.fn() }) }));
vi.mock("@/shared/api/generated/outreach/outreach", () => ({
  useGetWritingRules: () => ({ data: api.data, isLoading: false, error: null }),
  getGetWritingRulesQueryKey: () => ["writing"],
  saveWritingRules: api.save,
}));

const view = (fields: Partial<WritingRulesView> = {}): WritingRulesView => ({
  phrases: ["leverage", "synergy"], openers: ["circle back"], caps: { linkedin_connect: 40, linkedin_message: 60, email: 100 }, retry: false,
  partner_caps: { linkedin_connect: 40, linkedin_message: 60, email: 100 }, partner_tone: "Write as one partner to another.", default_partner_tone: "Write as one partner to another.",
  default_phrases: [], default_openers: [], default_caps: { linkedin_connect: 40, linkedin_message: 60, email: 100 },
  counts: [{ message_type: "email", rule: "em_dash", label: "Em dash", count: 3 }], days: 30, can_edit: true, ...fields,
}); // prettier-ignore

describe("Settings: Writing rules", () => {
  beforeEach(() => {
    api.save.mockReset();
    api.save.mockResolvedValue(view());
    api.data = view();
  });

  it("shows what's broken and keeps the rewrite switch off to start", () => {
    render(<WritingRulesCard canEdit />);
    expect(screen.getByText(/Email: Em dash, 3/)).toBeTruthy();
    expect(screen.getByRole("switch").getAttribute("aria-checked")).toBe("false");
  });

  it("saves the list without blank lines, and the switch when it's turned on", async () => {
    render(<WritingRulesCard canEdit />);
    fireEvent.change(screen.getByLabelText("Banned words and phrases"), { target: { value: "leverage\n\n synergy \nmoreover\n" } });
    fireEvent.click(screen.getByRole("switch"));
    fireEvent.click(screen.getByRole("button", { name: /Save/ }));
    await waitFor(() => expect(api.save).toHaveBeenCalledWith(expect.objectContaining({ phrases: ["leverage", "synergy", "moreover"], retry: true })));
  });

  it("saves Partnerships' own limits and tone apart from Sales'", async () => {
    render(<WritingRulesCard canEdit />);
    fireEvent.change(screen.getByLabelText("Partnerships word limit: Email"), { target: { value: "140" } });
    fireEvent.change(screen.getByLabelText("Partnerships tone"), { target: { value: "Be a peer." } });
    fireEvent.click(screen.getByRole("button", { name: /Save/ }));
    await waitFor(() => expect(api.save).toHaveBeenCalledWith(expect.objectContaining({ caps: { linkedin_connect: 40, linkedin_message: 60, email: 100 }, partner_caps: { linkedin_connect: 40, linkedin_message: 60, email: 140 }, partner_tone: "Be a peer." })));
  });

  it("can't be changed by someone who isn't an admin", () => {
    api.data = view({ can_edit: false });
    render(<WritingRulesCard canEdit />);
    expect((screen.getByLabelText("Banned words and phrases") as HTMLTextAreaElement).disabled).toBe(true);
    expect(screen.getByText("Only an admin can change these.")).toBeTruthy();
  });
});
