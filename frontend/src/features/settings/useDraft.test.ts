import { act, renderHook } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { useDraft } from "./useDraft";

describe("useDraft", () => {
  it("is clean after a save, when the server's copy follows", () => {
    const { result, rerender } = renderHook(({ source }) => useDraft<{ n: number }>(source), { initialProps: { source: undefined as { n: number } | undefined } });
    rerender({ source: { n: 1 } });
    expect(result.current.draft).toEqual({ n: 1 });
    act(() => result.current.patch({ n: 2 }));
    expect(result.current.dirty).toBe(true);
    act(() => result.current.commit({ n: 2 }));
    expect(result.current.dirty).toBe(false);
    rerender({ source: { n: 2 } });
    expect(result.current.dirty).toBe(false);
  });

  it("keeps edits when the server copy changes underneath, and follows it when there are none", () => {
    const { result, rerender } = renderHook(({ source }) => useDraft<{ n: number }>(source), { initialProps: { source: { n: 1 } } });
    rerender({ source: { n: 5 } });
    expect(result.current.draft).toEqual({ n: 5 });
    act(() => result.current.patch({ n: 6 }));
    rerender({ source: { n: 7 } });
    expect(result.current.draft).toEqual({ n: 6 });
    expect(result.current.dirty).toBe(true);
  });
});
