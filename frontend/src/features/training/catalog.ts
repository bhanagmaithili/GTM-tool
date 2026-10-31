import type { SandboxFile, Simulation } from "./types";

// Versioned with the code (spec 32.2). Older versions are kept in earlier/ as <id>@<version>.json.
const current = import.meta.glob<Simulation>("/training/simulations/*.json", { eager: true, import: "default" });
const earlier = import.meta.glob<Simulation>("/training/simulations/earlier/*.json", { eager: true, import: "default" });
const sandboxes = import.meta.glob<SandboxFile>("/training/sandboxes/*.json", { import: "default" });

export const SIMULATIONS: Simulation[] = Object.values(current).sort((one, other) => one.title.localeCompare(other.title));
export const EARLIER_VERSIONS: Simulation[] = Object.values(earlier);

export function simulationById(id: string): Simulation | undefined {
  return SIMULATIONS.find((simulation) => simulation.id === id) ?? EARLIER_VERSIONS.find((simulation) => `${simulation.id}@${simulation.version}` === id);
}

export function forRoute(pathname: string): Simulation[] {
  return SIMULATIONS.filter((simulation) => simulation.routes.some((route) => pathname === route || pathname.startsWith(`${route}/`)));
}

export async function loadSandbox(name: string): Promise<SandboxFile> {
  const load = sandboxes[`/training/sandboxes/${name}.json`];
  return load ? load() : {};
}

/** The written guide: the same steps, for people who'd rather read (spec 32.5). */
export function guideOf(simulation: Simulation): string[] {
  return simulation.steps.map((step) => step.text);
}
