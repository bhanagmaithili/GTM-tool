import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { DomainCheckStatus } from "@/shared/api/generated/model";
import { EmailDomainCheckCard } from "./EmailDomainCheckCard";

const api = vi.hoisted(() => ({ data: null as unknown, put: vi.fn() }));

vi.mock("@tanstack/react-query", async (load) => ({ ...(await load<object>()), useQueryClient: () => ({ setQueryData: vi.fn() }) }));
vi.mock("@/shared/api/generated/outreach/outreach", () => ({
  useGetEmailDomainCheck: () => ({ data: api.data, isLoading: false, error: null }),
  getGetEmailDomainCheckQueryKey: () => ["domain-check"],
  switchEmailDomainCheck: api.put,
}));

const status = (fields: Partial<DomainCheckStatus> = {}): DomainCheckStatus => ({ on: false, can_edit: true, cap_per_hour: 200, per_run: 20, agent_ready: true, checks_24h: 14, accepted_24h: 9, flagged_24h: 4, waiting_24h: 1, note: null, ...fields });

describe("Settings: Check email domains with AI before flagging", () => {
  beforeEach(() => {
    api.put.mockReset();
    api.data = status();
    api.put.mockResolvedValue(status({ on: true }));
  });

  it("starts off, states the cap and shows the status line", () => {
    render(<EmailDomainCheckCard canEdit />);
    expect(screen.getByText("Check email domains with AI before flagging")).toBeTruthy();
    expect(screen.getByRole("switch").getAttribute("aria-checked")).toBe("false");
    expect(screen.getByText(/at most 200 company and domain pairs an hour/)).toBeTruthy();
    expect(screen.getByTestId("domain-check-status").textContent).toMatch(/14 checked in the last 24 hours · 9 accepted · 4 flagged · 1 waiting for an answer/);
  });

  it("turns it on", async () => {
    render(<EmailDomainCheckCard canEdit />);
    fireEvent.click(screen.getByRole("switch"));
    await waitFor(() => expect(api.put).toHaveBeenCalledWith({ on: true }));
  });

  it("can't be changed by a non-admin", () => {
    api.data = status({ can_edit: false });
    render(<EmailDomainCheckCard canEdit />);
    expect((screen.getByRole("switch") as HTMLButtonElement).disabled).toBe(true);
  });

  it("says when the Studio agent isn't set up yet", () => {
    api.data = status({ agent_ready: false, note: "The Studio agent for this check isn't set up yet, so nothing is checked." });
    render(<EmailDomainCheckCard canEdit />);
    expect(screen.getByText(/isn't set up yet/)).toBeTruthy();
  });
});
