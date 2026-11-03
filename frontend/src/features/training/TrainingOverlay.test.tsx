import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it } from "vitest";

import { startRun, type Run } from "./engine";
import { TrainingOverlay } from "./TrainingOverlay";
import type { Simulation } from "./types";

const SIMULATION: Simulation = {
  id: "pace", title: "Pace", personas: ["ae"], feature: "pace", spec_sections: ["53.7"], release: "v1", version: "v1", duration_min: 1, sandbox: "none",
  routes: ["/"], summary: "", learned: [],
  steps: [{ id: "one", action: "next", text: "First step" }, { id: "two", action: "next", text: "Second step" }],
} as Simulation;  // prettier-ignore

function Harness() {
  const [run, setRun] = useState<Run>(startRun(SIMULATION, "show_me"));
  return (
    <MemoryRouter>
      <TrainingOverlay simulation={SIMULATION} run={run} setRun={setRun} onPatch={() => undefined} onFinish={() => undefined} />
    </MemoryRouter>
  );
}

const pass = (ms: number) => act(() => new Promise((done) => setTimeout(done, ms)));

describe("Show me's pace (spec 53.7)", () => {
  beforeEach(() => window.localStorage.setItem("crm.training.speed", "50"));
  afterEach(() => window.localStorage.clear());

  it("stays on a step until Next is pressed, and Back goes back", async () => {
    render(<Harness />);
    expect(screen.getByText("First step")).toBeInTheDocument();
    await pass(300);
    expect(screen.getByText("First step")).toBeInTheDocument();
    expect(screen.getByRole("switch", { name: "Autoplay" })).toHaveAttribute("aria-checked", "false");
    await userEvent.click(await screen.findByRole("button", { name: "Next" }));
    expect(await screen.findByText("Second step")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Back" }));
    expect(await screen.findByText("First step")).toBeInTheDocument();
  });

  it("moves on by itself with autoplay on, as before", async () => {
    window.localStorage.setItem("crm.training.autoplay", "on");
    render(<Harness />);
    expect(screen.getByText("First step")).toBeInTheDocument();
    await pass(300);
    expect(await screen.findByText("Second step")).toBeInTheDocument();
  });

  it("remembers the switch", async () => {
    render(<Harness />);
    await userEvent.click(screen.getByRole("switch", { name: "Autoplay" }));
    expect(window.localStorage.getItem("crm.training.autoplay")).toBe("on");
  });
});
