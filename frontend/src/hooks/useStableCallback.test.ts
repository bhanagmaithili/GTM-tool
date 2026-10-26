import { renderHook } from "@testing-library/react";
import { expect, it } from "vitest";

import { useStableCallback } from "./useStableCallback";

it("keeps one identity across renders and calls the latest function", () => {
  const { result, rerender } = renderHook(({ n }) => useStableCallback(() => n), {
    initialProps: { n: 1 },
  });
  const first = result.current;
  expect(first()).toBe(1);

  rerender({ n: 2 });
  expect(result.current).toBe(first);
  expect(result.current()).toBe(2);
});
