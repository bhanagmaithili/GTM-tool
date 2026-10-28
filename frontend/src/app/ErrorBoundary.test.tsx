import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import ErrorBoundary from "./ErrorBoundary";

let shouldThrow = true;

function Flaky({ label }: { label: string }) {
  if (shouldThrow) throw new Error("widget crashed");
  return <div>{label}</div>;
}

beforeEach(() => {
  shouldThrow = true;
  // React logs caught render errors; keep the test output readable.
  vi.spyOn(console, "error").mockImplementation(() => {});
});

afterEach(() => {
  vi.restoreAllMocks();
});

it("keeps the shell around a crashed route and recovers when the path changes", () => {
  const { rerender } = render(
    <div>
      <nav>Shell nav</nav>
      <ErrorBoundary variant="route" resetKey="/pipeline">
        <Flaky label="Pipeline page" />
      </ErrorBoundary>
    </div>,
  );

  expect(screen.getByText("Shell nav")).toBeInTheDocument();
  expect(screen.getByRole("alert")).toHaveTextContent("This page hit an error");

  shouldThrow = false;
  rerender(
    <div>
      <nav>Shell nav</nav>
      <ErrorBoundary variant="route" resetKey="/tasks">
        <Flaky label="Tasks page" />
      </ErrorBoundary>
    </div>,
  );
  expect(screen.queryByRole("alert")).toBeNull();
  expect(screen.getByText("Tasks page")).toBeInTheDocument();
});

it("lets the user retry a crashed route in place", () => {
  render(
    <ErrorBoundary variant="route" resetKey="/pipeline">
      <Flaky label="Pipeline page" />
    </ErrorBoundary>,
  );
  shouldThrow = false;
  fireEvent.click(screen.getByRole("button", { name: "Try again" }));
  expect(screen.getByText("Pipeline page")).toBeInTheDocument();
});

it("still shows the full-screen fallback at the app level", () => {
  render(
    <ErrorBoundary>
      <Flaky label="App" />
    </ErrorBoundary>,
  );
  expect(screen.getByRole("alert")).toHaveTextContent("Something went wrong");
});
