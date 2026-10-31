import { describe, expect, it, vi } from "vitest";

import { EARLIER_VERSIONS, guideOf, SIMULATIONS } from "./catalog";
import { placeCard } from "./TrainingCards";
import { advance, backToChoice, choose, END, followingStep, goBack, otherPath, problemsWith, startRun, stepOf, wrongClick, type Run } from "./engine";
import { answer, applyPatch, createSandbox, fill, installSandbox, removeSandbox } from "./sandbox";
import type { Simulation } from "./types";
import openapi from "@/shared/api/openapi.json";

const GO_LIVE = [
  "annie-sourcing-review", "annie-backlog-contacts", "rep-dashboard-intent", "rep-stage-change-note", "rep-review-send", "rep-replies", "rep-campaign-pause", "rep-calling", "rep-prospect-engagement", "rep-linkedin-setup", "rep-inbox-status", "rep-watchtower", "admin-settings",
]; // prettier-ignore

function finishedBy(simulation: Simulation, pick: (run: Run) => string): Run {
  let run = startRun(simulation, "let_me_try");
  for (let guard = 0; run.stepId && guard < 200; guard += 1) {
    const step = stepOf(simulation, run.stepId);
    run = step?.choices ? choose(run, simulation, pick(run)) : advance(run, simulation);
  }
  expect(run.stepId).toBeNull();
  return run;
}

describe("the simulations", () => {
  it("has every go-live simulation, and not the one v2.5 removed", () => {
    const ids = SIMULATIONS.map((simulation) => simulation.id);
    for (const id of GO_LIVE) expect(ids).toContain(id);
    expect(ids).not.toContain("annie-agency-review");
  });

  it.each(SIMULATIONS.map((simulation) => [simulation.id, simulation] as const))("%s joins up, and every branch reaches the end", (_id, simulation) => {
    expect(problemsWith(simulation)).toEqual([]);
    expect(simulation.summary.length).toBeGreaterThan(10);
    expect(simulation.learned.length).toBeGreaterThan(0);
    expect(simulation.routes.length).toBeGreaterThan(0);
    expect(guideOf(simulation).length).toBe(simulation.steps.length);
    const choices = simulation.steps.flatMap((step) => Object.keys(step.choices ?? {}).map((name) => ({ step: step.id, name })));
    for (const choice of choices) {
      const run = finishedBy(simulation, (current) => (current.stepId === choice.step ? choice.name : Object.keys(stepOf(simulation, current.stepId)?.choices ?? {})[0]));
      expect(run.branchesTried).toContain(`${choice.step}:${choice.name}`);
    }
    finishedBy(simulation, (current) => Object.keys(stepOf(simulation, current.stepId)?.choices ?? {})[0]);
  });

  it("keeps older versions apart", () => {
    expect(Array.isArray(EARLIER_VERSIONS)).toBe(true);
  });
});

const simulation: Simulation = {
  id: "x", title: "X", personas: ["ae"], feature: "f", spec_sections: ["1"], release: "v1", version: "v1", duration_min: 1, sandbox: "s", routes: ["/x"], summary: "Summary here", learned: ["A"],
  steps: [
    { id: "a", text: "A", action: "next" },
    { id: "b", text: "B", action: "choose", choices: { one: { then: "c-one" }, two: { then: "c-two" } } },
    { id: "c-one", text: "C1", action: "next", next: END },
    { id: "c-two", text: "C2", action: "next", next: "d" },
    { id: "d", text: "D", action: "next" },
  ],
}; // prettier-ignore

describe("where the card goes on a phone", () => {
  const rect = (top: number, bottom: number) => ({ top, bottom, left: 0, right: 100, width: 100, height: bottom - top }) as DOMRect;

  it("sits along the bottom unless that would cover what it's pointing at", () => {
    vi.stubGlobal("innerWidth", 375);
    vi.stubGlobal("innerHeight", 800);
    expect(placeCard(rect(100, 140)).bottom).toBe(12);
    expect(placeCard(rect(600, 640)).top).toBe(44);
    vi.unstubAllGlobals();
  });
});

describe("the engine", () => {
  it("goes through in order, back, and on through a choice", () => {
    let run = startRun(simulation, "show_me");
    run = advance(run, simulation);
    expect(run.stepId).toBe("b");
    run = goBack(run);
    expect(run.stepId).toBe("a");
    run = advance(run, simulation);
    run = choose(run, simulation, "two");
    expect(run.stepId).toBe("c-two");
    expect(run.branchesTried).toEqual(["b:two"]);
    run = advance(run, simulation);
    expect(run.stepId).toBe("d");
    run = advance(run, simulation);
    expect(run.stepId).toBeNull();
    expect(run.stepsCompleted).toBe(4);
  });

  it("offers the other path, and goes back to that choice", () => {
    let run = startRun(simulation, "let_me_try");
    run = advance(run, simulation);
    run = choose(run, simulation, "one");
    run = advance(run, simulation);
    expect(run.stepId).toBeNull();
    const other = otherPath(run, simulation);
    expect(other).toEqual({ stepId: "b", choices: ["two"] });
    run = backToChoice(run, "b");
    expect(run.stepId).toBe("b");
    run = choose(run, simulation, "two");
    run = advance(run, simulation);
    run = advance(run, simulation);
    expect(otherPath(run, simulation)).toBeNull();
    expect(run.branchesTried).toEqual(["b:one", "b:two"]);
  });

  it("counts wrong clicks by step", () => {
    let run = startRun(simulation, "let_me_try");
    run = wrongClick(wrongClick(run));
    expect(run.wrongClicks).toEqual({ a: 2 });
  });

  it("says what's wrong with a bad file", () => {
    const bad: Simulation = { ...simulation, steps: [{ id: "a", text: "A", action: "click" }, { id: "a", text: "B", action: "type", target: "t" }, { id: "z", text: "Z", action: "next", next: "nowhere" }, { id: "y", text: "Y", action: "choose" }] }; // prettier-ignore
    const problems = problemsWith(bad).join(" ");
    expect(problems).toContain("share an ID");
    expect(problems).toContain("needs a target");
    expect(problems).toContain("needs a value");
    expect(problems).toContain("nowhere");
    expect(problems).toContain("nothing to choose");
  });

  it("finds the next step", () => {
    expect(followingStep(simulation, simulation.steps[0])).toBe("b");
    expect(followingStep(simulation, simulation.steps[2])).toBeNull();
  });
});

describe("the sandbox", () => {
  const spec = openapi as never;

  it("fills out what a schema promises, keeping what's given", () => {
    const schema = { type: "object", required: ["id", "name", "tags", "count", "on", "maybe"], properties: { id: { type: "string", format: "uuid" }, name: { type: "string" }, tags: { type: "array", items: { type: "string" } }, count: { type: "integer" }, on: { type: "boolean" }, maybe: { anyOf: [{ type: "string" }, { type: "null" }] }, optional: { type: "string" } } };
    expect(fill(spec, schema as never, { name: "Ada" })).toEqual({ id: "00000000-0000-4000-8000-000000000000", name: "Ada", tags: [], count: 0, on: false, maybe: null });
  });

  it("answers reads from its file, and gives every field the schema requires", async () => {
    const sandbox = createSandbox({ reads: { "/api/v2/outreach/review": { rep: { id: "u1", name: "Ada" } } } }, spec);
    const body = await answer(sandbox, "GET", "/api/v2/outreach/review").json();
    expect(body.rep.name).toBe("Ada");
    expect(body.due_today).toEqual([]);
    expect(body.paused).toEqual([]);
    expect(body.can_choose_rep).toBe(false);
  });

  it("matches a path with an ID in it", async () => {
    const sandbox = createSandbox({ reads: { "/api/v2/sourcing/queue/{id}": { company_name: "Acme" } } }, spec);
    const body = await answer(sandbox, "GET", "/api/v2/sourcing/queue/abc").json();
    expect(body.company_name).toBe("Acme");
  });

  it("answers every write itself, and writes it down", async () => {
    const sandbox = createSandbox({}, spec);
    const response = answer(sandbox, "POST", "/api/v2/outreach/drafts/abc/skip");
    expect(response.status).toBe(204);
    expect(sandbox.intercepted).toEqual(["POST /api/v2/outreach/drafts/abc/skip"]);
    expect(answer(sandbox, "POST", "/api/v1/some/classic/thing").status).toBe(200);
  });

  it("gives My day's classic reads the shape they need, whichever simulation is running", async () => {
    const sandbox = createSandbox({}, spec);
    const scorecard = await answer(sandbox, "GET", "/api/v1/performance/scorecard").json();
    expect(scorecard.activity.metrics).toEqual([]);
    expect(scorecard.outcomes.metrics).toEqual([]);
    expect(await answer(sandbox, "GET", "/api/v1/some/list").json()).toEqual([]);
  });

  it("changes a read when a step says so, and back", async () => {
    const sandbox = createSandbox({ reads: { "/api/v2/migration": { merge_stop_percent: 30 } } }, spec);
    applyPatch(sandbox, { set: { "/api/v2/migration": { merge_stop_percent: 45 } } });
    expect((await answer(sandbox, "GET", "/api/v2/migration").json()).merge_stop_percent).toBe(45);
    applyPatch(sandbox, { reset: ["/api/v2/migration"] });
    expect((await answer(sandbox, "GET", "/api/v2/migration").json()).merge_stop_percent).toBe(30);
  });

  it("lets no write out while it's on, whatever the address, and puts fetch back afterwards", async () => {
    const calls: string[] = [];
    const original = window.fetch;
    window.fetch = (async (input: RequestInfo | URL) => {
      calls.push(String(input));
      return new Response("{}", { status: 200, headers: { "content-type": "application/json" } });
    }) as typeof window.fetch;
    const fake = window.fetch;
    const sandbox = createSandbox({ me: { role: "ae" } }, spec);
    installSandbox(sandbox, "");
    try {
      await window.fetch("/api/v2/outreach/drafts/abc/approve", { method: "POST" });
      await window.fetch("/api/v1/deals/1", { method: "PATCH" });
      await window.fetch("https://mail.google.com/send", { method: "POST" });
      await window.fetch("/api/v2/deals");
      expect(calls).toEqual([]);
      const me = await (await window.fetch("/api/v2/me")).json();
      expect(me.role).toBe("ae");
      expect(calls).toEqual(["/api/v2/me"]);
      expect(sandbox.intercepted).toHaveLength(3);
    } finally {
      removeSandbox();
    }
    expect(window.fetch).toBe(fake);
    window.fetch = original;
  });
});
