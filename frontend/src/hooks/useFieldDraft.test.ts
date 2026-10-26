import { act, renderHook } from "@testing-library/react";
import { expect, it } from "vitest";

import { useFieldDraft } from "./useFieldDraft";

it("follows the saved value while the field is not being edited", () => {
  const { result, rerender } = renderHook(({ saved }) => useFieldDraft(saved), {
    initialProps: { saved: "Send pricing" },
  });
  expect(result.current.draft).toBe("Send pricing");

  // e.g. "✓ Done" in the at-a-glance strip cleared the next step.
  rerender({ saved: "" });
  expect(result.current.draft).toBe("");
});

it("does not overwrite what the rep is typing, then re-syncs after blur", () => {
  const { result, rerender } = renderHook(({ saved }) => useFieldDraft(saved), {
    initialProps: { saved: "Send pricing" },
  });
  act(() => {
    result.current.begin();
    result.current.setDraft("Send pricing and MSA");
  });
  rerender({ saved: "Book demo" });
  expect(result.current.draft).toBe("Send pricing and MSA");

  act(() => { result.current.end(); });
  rerender({ saved: "Send pricing and MSA" });
  expect(result.current.draft).toBe("Send pricing and MSA");
  rerender({ saved: "Call on Friday" });
  expect(result.current.draft).toBe("Call on Friday");
});

it("resets to the saved value", () => {
  const { result } = renderHook(() => useFieldDraft("2026-11-02"));
  act(() => { result.current.setDraft("2026-11-09"); });
  act(() => { result.current.reset(); });
  expect(result.current.draft).toBe("2026-11-02");
});
