import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import type { ProspectDetail } from "@/shared/api/generated/model";
import { deleteProspect } from "@/shared/api/legacyProspects";
import { toast } from "@/shared/ui";
import { useProspectActions } from "./useProspectActions";

vi.mock("@/shared/api/legacyProspects", () => ({ deleteProspect: vi.fn(() => new Promise((resolve) => setTimeout(resolve, 10))) }));

const wrapper = ({ children }: { children: ReactNode }) => (
  <QueryClientProvider client={new QueryClient()}>
    <MemoryRouter>{children}</MemoryRouter>
  </QueryClientProvider>
);

describe("useProspectActions", () => {
  it("deletes once when Delete is pressed twice", async () => {
    const failed = vi.spyOn(toast, "error");
    const prospect = { id: "p1", name: "Ana Diaz", account: null } as unknown as ProspectDetail;
    const { result } = renderHook(() => useProspectActions(prospect, { onNewDeal: () => undefined, back: "/prospects" }), { wrapper });

    await act(async () => {
      // The second DELETE would 404 and show an error after the success.
      await Promise.all([result.current.remove(), result.current.remove()]);
    });

    expect(deleteProspect).toHaveBeenCalledTimes(1);
    expect(failed).not.toHaveBeenCalled();
  });
});
