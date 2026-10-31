import { useQueryClient } from "@tanstack/react-query";
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { useLocation, useNavigate } from "react-router-dom";

import { getGetTrainingQueryKey, recordTrainingProgress } from "@/shared/api/generated/training/training";
import { API_BASE } from "@/shared/api/http";
import { toast } from "@/shared/ui";
import { loadSandbox, simulationById } from "./catalog";
import { startRun, type Run } from "./engine";
import { TrainingOverlay } from "./TrainingOverlay";
import { applyPatch, createSandbox, installSandbox, removeSandbox, type Sandbox } from "./sandbox";
import type { Mode, SandboxPatch, Simulation } from "./types";

interface Training {
  active: boolean;
  starting: boolean;
  run: (simulationId: string, mode: Mode) => Promise<void>;
}

const Context = createContext<Training>({ active: false, starting: false, run: async () => undefined });

export function useTraining(): Training {
  return useContext(Context);
}

const UNSENT = "crm.training.unsent";

function remember(body: unknown): void {
  try {
    window.localStorage.setItem(UNSENT, JSON.stringify(body));
  } catch {
    // Storage can be unavailable. The run just isn't remembered if the send fails too.
  }
}

/** Training mode: real pages over a sandbox, with the overlay on top (spec 32.1). */
export function TrainingProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const { pathname } = useLocation();
  const [simulation, setSimulation] = useState<Simulation | null>(null);
  const [run, setRun] = useState<Run | null>(null);
  const [starting, setStarting] = useState(false);
  const sandbox = useRef<Sandbox | null>(null);
  const cameFrom = useRef("/training");

  // Anything a run couldn't save (a closed tab, a dropped connection) goes the next time the app opens.
  useEffect(() => {
    let body: string | null = null;
    try {
      body = window.localStorage.getItem(UNSENT);
    } catch {
      return;
    }
    if (!body) return;
    void recordTrainingProgress(JSON.parse(body)).then(
      () => window.localStorage.removeItem(UNSENT),
      () => undefined,
    );
  }, []);

  const begin = useCallback(
    async (simulationId: string, mode: Mode) => {
      const found = simulationById(simulationId);
      if (!found) return;
      setStarting(true);
      try {
        const [file, openapi] = await Promise.all([loadSandbox(found.sandbox), import("@/shared/api/openapi.json")]);
        cameFrom.current = pathname;
        // What the last page or run said doesn't belong in front of the first step.
        toast.dismiss();
        await queryClient.cancelQueries();
        const made = createSandbox(file, openapi.default as never);
        installSandbox(made, API_BASE);
        sandbox.current = made;
        queryClient.clear();
        setRun(startRun(found, mode));
        setSimulation(found);
      } finally {
        setStarting(false);
      }
    },
    [pathname, queryClient],
  );

  const finish = useCallback(
    (ended: Run, completed: boolean) => {
      const finishedSimulation = simulation;
      removeSandbox();
      toast.dismiss();
      sandbox.current = null;
      setSimulation(null);
      setRun(null);
      queryClient.clear();
      navigate(cameFrom.current);
      if (!finishedSimulation) return;
      // Only now: nothing is written while a simulation runs (spec 32.8).
      const body = {
        simulation_id: finishedSimulation.id, simulation_version: finishedSimulation.version, mode: ended.mode, started_at: ended.startedAt, completed, steps_completed: ended.stepsCompleted, branches_tried: ended.branchesTried, wrong_clicks: ended.wrongClicks,
      }; // prettier-ignore
      remember(body);
      void recordTrainingProgress(body).then(
        () => {
          window.localStorage.removeItem(UNSENT);
          void queryClient.invalidateQueries({ queryKey: getGetTrainingQueryKey() });
        },
        () => undefined,
      );
    },
    [navigate, queryClient, simulation],
  );

  const patch = useCallback(
    (change: SandboxPatch) => {
      if (!sandbox.current) return;
      applyPatch(sandbox.current, change);
      void queryClient.invalidateQueries();
    },
    [queryClient],
  );

  const value = useMemo(() => ({ active: simulation !== null, starting, run: begin }), [simulation, starting, begin]);
  return (
    <Context.Provider value={value}>
      {children}
      {simulation && run ? <TrainingOverlay simulation={simulation} run={run} setRun={setRun} onPatch={patch} onFinish={finish} /> : null}
    </Context.Provider>
  );
}
