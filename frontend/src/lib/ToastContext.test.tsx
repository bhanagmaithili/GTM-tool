import { act, render, screen } from "@testing-library/react";
import { useEffect } from "react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { ToastProvider, useToast } from "./ToastContext";

beforeEach(() => {
  vi.useFakeTimers();
});

afterEach(() => {
  vi.useRealTimers();
});

it("keeps each toast's own deadline when another toast is added", () => {
  let api: ReturnType<typeof useToast> | null = null;
  function Grab() {
    api = useToast();
    return null;
  }
  render(<ToastProvider><Grab /></ToastProvider>);

  act(() => { api!.show({ message: "first", durationMs: 5000 }); });
  act(() => { vi.advanceTimersByTime(3000); });
  act(() => { api!.show({ message: "second", durationMs: 5000 }); });

  // 5.5 s after the first toast: it must be gone. The old shared effect
  // restarted its timer when "second" arrived and kept it until 8 s.
  act(() => { vi.advanceTimersByTime(2500); });
  expect(screen.queryByText("first")).toBeNull();
  expect(screen.getByText("second")).toBeInTheDocument();

  act(() => { vi.advanceTimersByTime(2500); });
  expect(screen.queryByText("second")).toBeNull();
});

it("does not re-render consumers when toasts come and go", () => {
  const renders = vi.fn();
  let api: ReturnType<typeof useToast> | null = null;
  function Consumer() {
    const toast = useToast();
    api = toast;
    useEffect(() => { renders(); });
    return null;
  }
  render(<ToastProvider><Consumer /></ToastProvider>);
  expect(renders).toHaveBeenCalledTimes(1);
  const first = api;

  act(() => { api!.success("saved"); });
  act(() => { vi.advanceTimersByTime(6000); });

  expect(renders).toHaveBeenCalledTimes(1);
  expect(api).toBe(first);
});

it("clears a dismissed toast's timer", () => {
  let api: ReturnType<typeof useToast> | null = null;
  function Grab() {
    api = useToast();
    return null;
  }
  render(<ToastProvider><Grab /></ToastProvider>);
  let id = 0;
  act(() => { id = api!.info("hello"); });
  act(() => { api!.dismiss(id); });
  expect(screen.queryByText("hello")).toBeNull();
  expect(vi.getTimerCount()).toBe(0);
});
