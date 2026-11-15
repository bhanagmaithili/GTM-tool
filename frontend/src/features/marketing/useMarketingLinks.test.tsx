import { renderHook } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import type { ReactNode } from "react";
import { describe, expect, it } from "vitest";

import { useMarketingLinks } from "./useMarketingLinks";

const at = (path: string) => renderHook(() => useMarketingLinks(), { wrapper: ({ children }: { children: ReactNode }) => <MemoryRouter initialEntries={[path]}>{children}</MemoryRouter> }).result.current;

describe("links between the Marketing dashboard and inbox", () => {
  it("stay in the Marketing workspace, read-only, under /marketing", () => {
    for (const path of ["/marketing", "/marketing/inbound"]) expect(at(path)).toMatchObject({ readOnly: true, dashboard: "/marketing", inbound: "/marketing/inbound" });
  });

  it("keep the Sales paths and the write controls under /marketing-dashboard and /marketing-inbound", () => {
    for (const path of ["/marketing-dashboard", "/marketing-inbound"]) expect(at(path)).toMatchObject({ readOnly: false, dashboard: "/marketing-dashboard", inbound: "/marketing-inbound" });
  });
});
