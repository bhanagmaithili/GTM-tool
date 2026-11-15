import { render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ValidateFlagged } from "./ValidateFlagged";

const api = vi.hoisted(() => ({ flagged: vi.fn(), check: vi.fn() }));
const who = vi.hoisted(() => ({ canLookUp: true }));
vi.mock("@/shared/session/canLookUp", () => ({ useCanLookUp: () => who.canLookUp }));
vi.mock("@/shared/api/generated/email-check/email-check", () => ({
  getGetFlaggedEmailsQueryKey: (id: string) => ["flagged", id],
  useGetFlaggedEmails: () => api.flagged(),
  useCheckFlaggedEmails: () => ({ mutate: api.check, isPending: false }),
}));

const show = () =>
  render(
    <QueryClientProvider client={new QueryClient()}>
      <ValidateFlagged sequenceId="s1" />
    </QueryClientProvider>,
  );

describe("Validate flagged emails", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    api.flagged.mockReturnValue({ data: { total: 3, people: [], checking: 0, checked: 0, of: 0 } });
  });

  it("is an admin's button", () => {
    who.canLookUp = true;
    show();
    expect(screen.getByRole("button", { name: "Validate flagged emails (3)" })).toBeInTheDocument();
  });

  it("shows a rep no button", () => {
    who.canLookUp = false;
    show();
    expect(screen.queryByRole("button", { name: /Validate flagged emails/ })).toBeNull();
  });

  it("still shows a rep how far an admin's check has got", () => {
    who.canLookUp = false;
    api.flagged.mockReturnValue({ data: { total: 3, people: [], checking: 2, checked: 1, of: 3 } });
    show();
    expect(screen.getByText("Checked 1 of 3 flagged emails")).toBeInTheDocument();
  });
});
