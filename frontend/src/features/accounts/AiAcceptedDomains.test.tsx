import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { AccountDetail } from "@/shared/api/generated/model";
import { AccountDomains } from "./AccountDomains";

const api = vi.hoisted(() => ({ accepted: [] as unknown[], remove: vi.fn(), refresh: vi.fn(), set: vi.fn() }));

vi.mock("@tanstack/react-query", async (load) => ({ ...(await load<object>()), useQueryClient: () => ({ setQueryData: api.set, invalidateQueries: vi.fn() }), useMutation: () => ({ mutate: vi.fn(), mutateAsync: vi.fn(), isPending: false }) }));
vi.mock("@/shared/api/generated/outreach/outreach", () => ({
  useListAiAcceptedDomains: () => ({ data: api.accepted }),
  getListAiAcceptedDomainsQueryKey: (id: string) => ["ai-domains", id],
  useRemoveAiAcceptedDomain: (options: { mutation: { onSuccess: (left: unknown[], sent: { accountId: string; domain: string }) => void } }) => ({
    isPending: false,
    mutate: (sent: { accountId: string; domain: string }) => {
      api.remove(sent);
      options.mutation.onSuccess([], sent);
    },
  }),
}));
vi.mock("./useRefreshAccounts", () => ({ useRefreshAccounts: () => api.refresh }));

const account = { id: "a1", domain: "ssctech.com", domain_unresolved: false, additional_domains: ["ssc.co.uk"] } as unknown as AccountDetail;

describe("An account's domains: the ones the AI accepted", () => {
  beforeEach(() => {
    api.remove.mockReset();
    api.refresh.mockReset();
    api.set.mockReset();
    api.accepted = [{ domain: "sscinc.com", reason: "SS&C Technologies sends its mail from sscinc.com.", relation: "alias", confidence: "high", accepted_at: null }];
  });

  it("marks an AI-accepted domain apart from the account's own, with the reason on hover", () => {
    render(<AccountDomains account={account} canEdit />);
    expect(screen.getByText("ssc.co.uk")).toBeTruthy();
    const tag = screen.getByText(/sscinc\.com · Accepted by AI/).closest("[title]");
    expect(tag?.getAttribute("title")).toBe("Accepted by AI: SS&C Technologies sends its mail from sscinc.com.");
  });

  it("removes it with the X, and the account is read again so its people are flagged at once", () => {
    render(<AccountDomains account={account} canEdit />);
    fireEvent.click(screen.getByRole("button", { name: "Remove sscinc.com, accepted by AI" }));
    expect(api.remove).toHaveBeenCalledWith({ accountId: "a1", domain: "sscinc.com" });
    expect(api.set).toHaveBeenCalledWith(["ai-domains", "a1"], []);
    expect(api.refresh).toHaveBeenCalledWith("a1");
  });

  it("shows no X to someone who can't edit the account, and nothing when none is accepted", () => {
    const { rerender } = render(<AccountDomains account={account} canEdit={false} />);
    expect(screen.queryByRole("button", { name: /accepted by AI/ })).toBeNull();
    api.accepted = [];
    rerender(<AccountDomains account={account} canEdit={false} />);
    expect(screen.queryByText(/Accepted by AI/)).toBeNull();
  });
});
