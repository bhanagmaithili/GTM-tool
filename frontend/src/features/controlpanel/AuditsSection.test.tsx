import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { AuditsSection } from "./AuditsSection";

const turnOn = vi.fn();
vi.mock("@/shared/api/generated/marketing-control-panel/marketing-control-panel", async (original) => ({
  ...(await original<object>()),
  useListAudits: () => ({ isPending: false, isError: false, data: { enabled: false, audits: [] } }),
  useSetAuditSwitch: () => ({ isPending: false, mutate: turnOn }),
  useLoadAudits: () => ({ isPending: false, mutate: vi.fn() }),
  useRunAllAudits: () => ({ isPending: false, mutate: vi.fn() }),
  useRunAudit: () => ({ isPending: false, mutate: vi.fn() }),
}));

describe("the audits switch", () => {
  it("says what it costs, and only turns audit runs on after a confirm", () => {
    render(<QueryClientProvider client={new QueryClient()}><AuditsSection motionKey="be-found" /></QueryClientProvider>);
    expect(screen.getByText(/each Studio run is billed to Studio spend/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Switch on" }));
    expect(turnOn).not.toHaveBeenCalled();
    expect(screen.getByText(/billed to Studio spend\. This page does not know the price/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Turn audit runs on" }));
    expect(turnOn).toHaveBeenCalledWith({ data: { enabled: true } }, expect.anything());
  });

  it("cancelling the confirm changes nothing", () => {
    turnOn.mockClear();
    render(<QueryClientProvider client={new QueryClient()}><AuditsSection motionKey="be-found" /></QueryClientProvider>);
    fireEvent.click(screen.getByRole("button", { name: "Switch on" }));
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(turnOn).not.toHaveBeenCalled();
  });
});
