import { renderHook } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { useCanLookUp } from "./canLookUp";

const auth = vi.hoisted(() => ({ value: { isAdmin: false, isImpersonating: false } }));
vi.mock("./auth", () => ({ useAuth: () => auth.value }));

describe("who can run Re-enrich and Validate email", () => {
  it.each([
    ["an admin", true, false, true],
    ["an admin viewing as a rep", false, true, true],
    ["a rep", false, false, false],
  ])("%s", (_who, isAdmin, isImpersonating, allowed) => {
    auth.value = { isAdmin, isImpersonating };
    expect(renderHook(() => useCanLookUp()).result.current).toBe(allowed);
  });
});
