import { useQueryClient } from "@tanstack/react-query";
import { HelpCircle, Play } from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useLocation } from "react-router-dom";

import { WatchtowerUpdateSteps } from "@/features/reach/WatchtowerUpdate";
import { useGetMyLinkedinSend } from "@/shared/api/generated/linkedin-send/linkedin-send";
import { getGetTrainingQueryKey, laterForRelease, useGetTraining } from "@/shared/api/generated/training/training";
import type { ReleaseView } from "@/shared/api/generated/model";
import { Button, Dialog, Popover, PopoverContent, PopoverTrigger } from "@/shared/ui";
import { forRoute, simulationById } from "./catalog";
import { useTraining } from "./TrainingProvider";
import { RELEASE_NOTES_PAUSED } from "./pause";

const SHOWN_THIS_VISIT = "crm.training.shown";

function shownThisVisit(): boolean {
  try {
    return window.sessionStorage.getItem(SHOWN_THIS_VISIT) === "1";
  } catch {
    return false;
  }
}

function markShown(): void {
  try {
    window.sessionStorage.setItem(SHOWN_THIS_VISIT, "1");
  } catch {
    // It'd show once more next page. Nothing breaks.
  }
}

/** "What's new": once per login, for what's changed for this person (spec 32.4). An out-of-date Watchtower comes first, here, with the download. Skipping it here means a send stops them. */
export function WhatsNew() {
  const queryClient = useQueryClient();
  const { active, run } = useTraining();
  const { data } = useGetTraining({ query: { enabled: !active, staleTime: 300_000 } });
  const mine = useGetMyLinkedinSend({ query: { enabled: !active, staleTime: 300_000 } });
  const [release, setRelease] = useState<ReleaseView | null>(null);
  const [closed, setClosed] = useState(shownThisVisit);
  useEffect(() => {
    if (!RELEASE_NOTES_PAUSED && !active && data?.whats_new.length && !shownThisVisit()) setRelease(data.whats_new[0]);
  }, [active, data]);
  const update = !closed && mine.data?.update_required ? mine.data : null;
  if ((!(release && data) && !update) || active) return null;
  const close = () => {
    markShown();
    setClosed(true);
    setRelease(null);
  };
  const later = () => {
    close();
    if (release) void laterForRelease(release.id).then(() => queryClient.invalidateQueries({ queryKey: getGetTrainingQueryKey() }));
  };
  // Someone who's both an admin and Annie has the same note under each persona, and reads it once.
  const notes = release && data ? [...new Set(data.personas.map((who) => release.notes[who]).filter(Boolean))] : [];
  return (
    <Dialog
      open
      onOpenChange={(open) => !open && later()}
      title={release ? `What's new: ${release.title}` : `Update Watchtower to ${update?.min_version}`}
      footer={
        <Button variant="ghost" onClick={later}>
          Later
        </Button>
      }
    >
      <div className="flex flex-col gap-3 text-sm text-fg">
        {update ? (
          <section aria-label="Update Watchtower" className="flex flex-col gap-2 rounded-md border border-warning bg-warning-soft p-3">
            {release ? <h3 className="font-medium">Update Watchtower to {update.min_version}</h3> : null}
            <WatchtowerUpdateSteps mine={update} />
          </section>
        ) : null}
        {notes.map((line) => (
          <p key={line} className="break-words">
            {line}
          </p>
        ))}
        <ul className="flex flex-col gap-2">
          {(release?.mine ?? []).map((id) => {
            const simulation = simulationById(id);
            if (!simulation || data?.statuses.some((item) => item.simulation_id === id && item.status === "completed")) return null;
            return (
              <li key={id} className="flex flex-wrap items-center justify-between gap-2">
                <span className="min-w-0 flex-1 basis-48 break-words">
                  {simulation.title} <span className="text-xs text-fg-muted">{simulation.duration_min} min</span>
                </span>
                <Button
                  size="sm"
                  variant="primary"
                  onClick={() => {
                    close();
                    void run(id, "let_me_try");
                  }}
                >
                  Run the simulation
                </Button>
              </li>
            );
          })}
        </ul>
      </div>
    </Dialog>
  );
}

/** Required training for this page: it doesn't block anything (spec 32.4). */
export function TrainingBanner() {
  const { pathname } = useLocation();
  const { active, run } = useTraining();
  const { data } = useGetTraining({ query: { enabled: !active, staleTime: 300_000 } });
  const [hidden, setHidden] = useState(hiddenThisVisit);
  if (active || !data) return null;
  const simulation = forRoute(pathname).find((item) => data.required.includes(item.id) && !hidden.includes(item.id));
  if (!simulation) return null;
  const notNow = () => {
    const next = [...hidden, simulation.id];
    setHidden(next);
    hideThisVisit(next);
  };
  return (
    <div role="status" className="flex flex-wrap items-center justify-between gap-2 border-b border-line bg-surface-overlay px-4 py-2 font-ui text-xs text-fg">
      <span className="min-w-0 flex-1 basis-56 break-words">
        Training for this page: <span className="font-medium">{simulation.title}</span>, a {simulation.duration_min}-minute walkthrough on made-up data.
      </span>
      <div className="flex items-center gap-1.5">
        <Button size="sm" variant="ghost" onClick={notNow}>
          Not now
        </Button>
        <Button size="sm" variant="primary" onClick={() => void run(simulation.id, "let_me_try")}>
          <Play aria-hidden className="size-3.5" /> Start training
        </Button>
      </div>
    </div>
  );
}

const HIDDEN_THIS_VISIT = "crm.training.banner_hidden";

function hiddenThisVisit(): string[] {
  try {
    return JSON.parse(window.sessionStorage.getItem(HIDDEN_THIS_VISIT) ?? "[]") as string[];
  } catch {
    return [];
  }
}

function hideThisVisit(ids: string[]): void {
  try {
    window.sessionStorage.setItem(HIDDEN_THIS_VISIT, JSON.stringify(ids));
  } catch {
    // It comes back on the next page. Nothing breaks.
  }
}

/** "?": the simulations for the page you're on (spec 32.5). */
export function PageHelp() {
  const { pathname } = useLocation();
  const { active, run } = useTraining();
  const [open, setOpen] = useState(false);
  if (active) return null;
  const simulations = forRoute(pathname);
  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger asChild>
        <Button variant="ghost" size="icon" aria-label="Help for this page" data-tour="page-help">
          <HelpCircle />
        </Button>
      </PopoverTrigger>
      <PopoverContent className="flex w-72 flex-col gap-2 text-sm">
        {simulations.length ? (
          simulations.map((simulation) => (
            <button
              key={simulation.id}
              type="button"
              className="rounded px-2 py-1.5 text-left break-words hover:bg-surface-overlay"
              onClick={() => {
                setOpen(false);
                void run(simulation.id, "let_me_try");
              }}
            >
              {simulation.title} <span className="text-xs text-fg-muted">{simulation.duration_min} min</span>
            </button>
          ))
        ) : (
          <p className="px-2 py-1.5 text-fg-muted">There's no walkthrough for this page yet.</p>
        )}
        <Link to="/training" onClick={() => setOpen(false)} className="border-t border-line-subtle px-2 pt-2 text-xs text-accent hover:underline">
          All training
        </Link>
      </PopoverContent>
    </Popover>
  );
}
