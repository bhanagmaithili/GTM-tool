import type { Mode, Simulation, Step } from "./types";

export const END = "end";

export interface Run {
  simulationId: string;
  mode: Mode;
  stepId: string | null;
  history: string[];
  stepsCompleted: number;
  branchesTried: string[];
  wrongClicks: Record<string, number>;
  startedAt: string;
}

export function startRun(simulation: Simulation, mode: Mode, now: Date = new Date()): Run {
  return { simulationId: simulation.id, mode, stepId: simulation.steps[0]?.id ?? null, history: [], stepsCompleted: 0, branchesTried: [], wrongClicks: {}, startedAt: now.toISOString() };
}

export function stepOf(simulation: Simulation, id: string | null): Step | null {
  return simulation.steps.find((step) => step.id === id) ?? null;
}

/** The step after this one: where it says, or the next in the file. */
export function followingStep(simulation: Simulation, step: Step): string | null {
  if (step.next) return step.next === END ? null : step.next;
  const index = simulation.steps.indexOf(step);
  return simulation.steps[index + 1]?.id ?? null;
}

export function advance(run: Run, simulation: Simulation, target?: string | null): Run {
  const step = stepOf(simulation, run.stepId);
  if (!step) return run;
  const next = target === undefined ? followingStep(simulation, step) : target === END ? null : target;
  return { ...run, stepId: next, history: [...run.history, step.id], stepsCompleted: run.stepsCompleted + 1 };
}

export function goBack(run: Run): Run {
  if (!run.history.length) return run;
  const previous = run.history[run.history.length - 1];
  return { ...run, stepId: previous, history: run.history.slice(0, -1), stepsCompleted: Math.max(0, run.stepsCompleted - 1) };
}

export function choose(run: Run, simulation: Simulation, choice: string): Run {
  const step = stepOf(simulation, run.stepId);
  const outcome = step?.choices?.[choice];
  if (!step || !outcome) return run;
  const key = `${step.id}:${choice}`;
  const tried = run.branchesTried.includes(key) ? run.branchesTried : [...run.branchesTried, key];
  return advance({ ...run, branchesTried: tried }, simulation, outcome.then ?? undefined);
}

export function wrongClick(run: Run): Run {
  if (!run.stepId) return run;
  return { ...run, wrongClicks: { ...run.wrongClicks, [run.stepId]: (run.wrongClicks[run.stepId] ?? 0) + 1 } };
}

/** The last choice this run made, with any it hasn't tried: what "Try the other path" goes back to. */
export function otherPath(run: Run, simulation: Simulation): { stepId: string; choices: string[] } | null {
  const visited = [...run.history].reverse();
  for (const id of visited) {
    const step = stepOf(simulation, id);
    if (!step?.choices) continue;
    const untried = Object.keys(step.choices).filter((choice) => !run.branchesTried.includes(`${id}:${choice}`));
    if (untried.length) return { stepId: id, choices: untried };
  }
  return null;
}

export function backToChoice(run: Run, stepId: string): Run {
  const index = run.history.lastIndexOf(stepId);
  return { ...run, stepId, history: index >= 0 ? run.history.slice(0, index) : run.history };
}

/** What's wrong with a simulation's file, if anything. The build fails on these (spec 32.7). */
export function problemsWith(simulation: Simulation): string[] {
  const problems: string[] = [];
  const ids = new Set(simulation.steps.map((step) => step.id));
  if (ids.size !== simulation.steps.length) problems.push("Two steps share an ID.");
  const known = (target: string | undefined, where: string) => {
    if (target && target !== END && !ids.has(target)) problems.push(`${where} goes to ${target}, which isn't a step.`);
  };
  for (const step of simulation.steps) {
    known(step.next, `${step.id}'s next`);
    for (const [name, outcome] of Object.entries(step.choices ?? {})) known(outcome.then, `${step.id}'s choice ${name}`);
    if (step.action === "choose" && !Object.keys(step.choices ?? {}).length) problems.push(`${step.id} is a choice with nothing to choose.`);
    if ((step.action === "click" || step.action === "type" || step.action === "select") && !step.target) problems.push(`${step.id} needs a target for ${step.action}.`);
    if ((step.action === "type" || step.action === "select") && step.value === undefined) problems.push(`${step.id} needs a value for ${step.action}.`);
  }
  // Every step can be reached, going by every branch.
  const reached = new Set<string>();
  const walk = (id: string | null) => {
    if (!id || reached.has(id)) return;
    reached.add(id);
    const step = simulation.steps.find((item) => item.id === id);
    if (!step) return;
    const branches = Object.values(step.choices ?? {}).map((outcome) => outcome.then).filter((then): then is string => Boolean(then));
    if (branches.length) branches.forEach((then) => walk(then === END ? null : then));
    if (!branches.length || Object.values(step.choices ?? {}).some((outcome) => !outcome.then)) walk(followingStep(simulation, step));
  };
  walk(simulation.steps[0]?.id ?? null);
  for (const step of simulation.steps) if (!reached.has(step.id)) problems.push(`Nothing leads to ${step.id}.`);
  return problems;
}
