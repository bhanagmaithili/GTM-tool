import { fireEvent, render } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { useListKeys } from "./useListKeys";

function Harness({ onOpen }: { onOpen: (row: string) => void }) {
  useListKeys({ rows: ["a", "b"], onOpen, onToggle: vi.fn(), onView: vi.fn(), onHelp: vi.fn() });
  return null;
}

describe("the Accounts list keys", () => {
  it("leave ⌘K and Ctrl+K to the search: no row moves, nothing opens, and the key isn't swallowed", () => {
    const onOpen = vi.fn();
    render(<Harness onOpen={onOpen} />);
    fireEvent.keyDown(window, { key: "j" });
    const reachedSearch = vi.fn();
    window.addEventListener("keydown", reachedSearch);
    for (const modifier of [{ metaKey: true }, { ctrlKey: true }]) {
      const event = new KeyboardEvent("keydown", { key: "k", bubbles: true, cancelable: true, ...modifier });
      window.dispatchEvent(event);
      expect(event.defaultPrevented).toBe(false);
    }
    fireEvent.keyDown(window, { key: "Enter" });
    expect(onOpen).toHaveBeenCalledWith("a"); // k with a modifier didn't move the highlighted row
    expect(reachedSearch).toHaveBeenCalledTimes(3);
    window.removeEventListener("keydown", reachedSearch);
  });
});
