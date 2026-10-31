import { act, fireEvent, renderHook } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { useQueueKeyboard } from "./useQueueKeyboard";

function setup(reviewable: (id: string) => boolean = () => true) {
  const onToggle = vi.fn();
  const onAction = vi.fn();
  const hook = renderHook(() => useQueueKeyboard({ ids: ["a", "b", "c"], openId: null, onToggle, onAction, reviewable }));
  return { ...hook, onToggle, onAction };
}

const press = (key: string, target: Window | Element = window) => act(() => void fireEvent.keyDown(target, { key }));

describe("queue keyboard", () => {
  afterEach(() => {
    document.body.innerHTML = "";
  });

  it("moves with J and K, and stops at the ends", () => {
    const { result } = setup();
    press("j");
    expect(result.current.cursor).toBe("a");
    press("j");
    press("j");
    press("j");
    expect(result.current.cursor).toBe("c");
    press("k");
    expect(result.current.cursor).toBe("b");
  });

  it("opens with Enter, and approves, ignores and comments on the current row", () => {
    const { onToggle, onAction } = setup();
    press("j");
    press("Enter");
    expect(onToggle).toHaveBeenCalledWith("a");
    press("a");
    expect(onAction).toHaveBeenLastCalledWith("approve", "a");
    press("I");
    expect(onAction).toHaveBeenLastCalledWith("ignore", "a");
    press("c");
    expect(onAction).toHaveBeenLastCalledWith("comment", "a");
  });

  it("does nothing with no row picked, or on a row that can't be reviewed", () => {
    const first = setup();
    press("a");
    expect(first.onAction).not.toHaveBeenCalled();
    first.unmount();

    const second = setup(() => false);
    press("j");
    press("a");
    expect(second.onAction).not.toHaveBeenCalled();
  });

  it("stays out of the way while typing or with a dialog open", () => {
    const { onAction, result } = setup();
    press("j");
    const input = document.createElement("input");
    document.body.append(input);
    press("a", input);
    expect(onAction).not.toHaveBeenCalled();
    input.remove();

    const dialog = document.createElement("div");
    dialog.setAttribute("role", "dialog");
    document.body.append(dialog);
    press("a");
    press("j");
    expect(onAction).not.toHaveBeenCalled();
    expect(result.current.cursor).toBe("a");
  });

  it("leaves Enter on a button to that button, and modified keys to the browser", () => {
    const { onToggle, onAction } = setup();
    press("j");
    const button = document.createElement("button");
    document.body.append(button);
    press("Enter", button);
    expect(onToggle).not.toHaveBeenCalled();
    act(() => void fireEvent.keyDown(window, { key: "a", metaKey: true }));
    expect(onAction).not.toHaveBeenCalled();
  });
});
