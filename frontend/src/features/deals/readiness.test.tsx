import { renderHook } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { useReadiness } from "./readiness";

const spy = vi.hoisted(() => ({ invalidate: vi.fn(), set: vi.fn(), onSuccess: null as null | ((fresh: unknown) => void) }));

vi.mock("@tanstack/react-query", async (load) => ({ ...(await load<object>()), useQueryClient: () => ({ invalidateQueries: spy.invalidate, setQueryData: spy.set }) }));
vi.mock("@/shared/api/generated/meddpicc/meddpicc", () => ({
  getGetDealReadinessQueryKey: (id: string) => ["readiness", id],
  useGetDealReadiness: () => ({ data: { items: [] } }),
  useReadDealNotes: (options: { mutation: { onSuccess: (fresh: unknown) => void } }) => {
    spy.onSuccess = options.mutation.onSuccess;
    return { mutate: vi.fn(), mutateAsync: vi.fn(), isPending: false };
  },
}));
vi.mock("@/shared/api/generated/deals/deals", () => ({ getGetDealQueryKey: (id: string) => ["deal", id] }));

describe("useReadiness", () => {
  it("after a read, refreshes the deal too, so the MEDDPICC cards show its reason and time", () => {
    renderHook(() => useReadiness("d1", undefined));
    spy.onSuccess?.({ items: [] });
    expect(spy.set).toHaveBeenCalledWith(["readiness", "d1"], { items: [] });
    expect(spy.invalidate).toHaveBeenCalledWith({ queryKey: ["deal", "d1"] });
  });
});
