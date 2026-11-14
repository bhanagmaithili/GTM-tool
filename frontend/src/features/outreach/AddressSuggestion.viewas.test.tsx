import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import type { AddressFinding } from "@/shared/api/generated/model";
import { AddressSuggestion } from "./AddressSuggestion";

const auth = vi.hoisted(() => ({ value: { isImpersonating: true, user: { name: "Bhavya Rao" } } }));
vi.mock("@/shared/session/auth", () => ({ useAuth: () => auth.value }));
vi.mock("@/shared/api/generated/outreach/outreach", () => ({ outreachDraftFindLinkedinAnswer: vi.fn() }));

const finding = { state: "found", suggestion_id: "s1", url: "https://www.linkedin.com/in/sunny-dhingra", via: "google", name: "Sunny Dhingra", company: "Acme", message: null } as AddressFinding;

describe("A found LinkedIn page while an admin views as the rep (14 Nov 2026)", () => {
  it("shows the page to check and says the answer is the rep's", () => {
    render(<AddressSuggestion draftId="d1" finding={finding} onRefused={vi.fn()} />);
    expect(screen.getByRole("link").getAttribute("href")).toContain("linkedin.com/in/sunny-dhingra");
    expect(screen.getByText("Accept or reject is for Bhavya.")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Accept" })).toBeNull();
  });

  it("keeps Accept and Reject for the rep themself", () => {
    auth.value = { isImpersonating: false, user: { name: "Bhavya Rao" } };
    render(<AddressSuggestion draftId="d1" finding={finding} onRefused={vi.fn()} />);
    expect(screen.getByRole("button", { name: "Accept" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Reject" })).toBeTruthy();
  });
});
