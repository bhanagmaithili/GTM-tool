import { act, fireEvent, render, renderHook } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { useListKeys } from "./useListKeys";

const rows = ["first", "second"];
const setup = () => {
  const handlers = { onOpen: vi.fn(), onToggle: vi.fn(), onView: vi.fn(), onHelp: vi.fn() };
  const hook = renderHook(() => useListKeys({ rows, ...handlers }));
  return { handlers, hook };
};
const press = (key: string) => act(() => void fireEvent.keyDown(window, { key }));

describe("useListKeys", () => {
  it("moves with j and k, opens with Enter and selects with x", () => {
    const { handlers, hook } = setup();

    press("j");
    press("j");
    expect(hook.result.current).toBe(1);
    press("k");
    expect(hook.result.current).toBe(0);
    press("Enter");
    expect(handlers.onOpen).toHaveBeenCalledWith("first");
    press("x");
    expect(handlers.onToggle).toHaveBeenCalledWith("first");
  });

  it("switches views with 1 to 5, and lists the keys with ?", () => {
    const { handlers } = setup();

    press("2");
    expect(handlers.onView).toHaveBeenCalledWith(1);
    press("?");
    expect(handlers.onHelp).toHaveBeenCalled();
  });

  it("stays out of the way while typing", () => {
    const { handlers } = setup();
    const { getByRole } = render(<input aria-label="Notes" />);

    fireEvent.keyDown(getByRole("textbox"), { key: "?" });
    fireEvent.keyDown(getByRole("textbox"), { key: "2" });
    expect(handlers.onHelp).not.toHaveBeenCalled();
    expect(handlers.onView).not.toHaveBeenCalled();
  });

  it("stays out of the way in a dialog", () => {
    const { handlers } = setup();
    render(<div role="dialog" />);

    press("?");
    expect(handlers.onHelp).not.toHaveBeenCalled();
  });
});
