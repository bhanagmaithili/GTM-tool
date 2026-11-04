import { useCallback, useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { useLocation, useNavigate } from "react-router-dom";

import { Button, Switch, toast } from "@/shared/ui";
import { advance, backToChoice, choose, goBack, otherPath, startRun, stepOf, wrongClick, type Run } from "./engine";
import { autoplayOn, fieldValue, keepAutoplay, pickOption, pressElement, speedFactor, tourElement, typeInto } from "./playback";
import { DummyModal, EndCard, FakeCursor, InstructionCard, ModeBanner, NotifyPreview, Spotlight, WorkingBar } from "./TrainingCards";
import type { Outcome, SandboxPatch, Simulation, Step } from "./types";
import { useTourTarget } from "./useTourTarget";

const SHOW_ME_PAUSE = 3000;
const sleep = (ms: number) => new Promise((done) => setTimeout(done, ms));

interface Props {
  simulation: Simulation;
  run: Run;
  setRun: (run: Run) => void;
  onPatch: (patch: SandboxPatch) => void;
  onFinish: (run: Run, completed: boolean) => void;
}

function needsThePage(step: Step): boolean {
  return step.action === "click" || step.action === "type" || step.action === "select";
}

/** The spotlight, the card and the rules for what can be clicked (spec 32.1). */
export function TrainingOverlay({ simulation, run, setRun, onPatch, onFinish }: Props) {
  const navigate = useNavigate();
  const location = useLocation();
  const step = stepOf(simulation, run.stepId);
  const { rect, missing } = useTourTarget(step?.target, step?.id ?? null);
  const [hint, setHint] = useState<string | null>(null);
  const [working, setWorking] = useState<{ label: string; progress: number } | null>(null);
  const [modal, setModal] = useState<{ title: string; body: string } | null>(null);
  const [notify, setNotify] = useState<Outcome["notify"] | null>(null);
  const [cursor, setCursor] = useState<{ x: number; y: number } | null>(null);
  const [typed, setTyped] = useState(false);
  // "Show me" shows a step, then waits for Next, unless autoplay is on (spec 53.7).
  const [autoplay, setAutoplay] = useState(autoplayOn);
  const [shown, setShown] = useState(false);
  const closeModal = useRef<(() => void) | null>(null);
  const latest = useRef(run);
  latest.current = run;
  const busy = useRef(false);
  const showMe = run.mode === "show_me";
  const speed = speedFactor();

  // A new step goes to its page, and starts with a clean card.
  useEffect(() => {
    setHint(null);
    setTyped(false);
    setShown(false);
    if (step?.route && `${location.pathname}${location.search}` !== step.route) navigate(step.route);
    // Only when the step changes: the page moving under it isn't a reason to go back.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [step?.id]);

  const play = useCallback(
    async (outcome: Outcome | undefined) => {
      if (!outcome) return;
      if (outcome.type_text) {
        const element = tourElement(outcome.type_text.target);
        if (element) await typeInto(element, outcome.type_text.text, 40 / speed);
      }
      if (outcome.fake_wait) {
        const total = (outcome.fake_wait.seconds * 1000) / speed;
        const started = Date.now();
        setWorking({ label: outcome.fake_wait.label, progress: 0 });
        while (Date.now() - started < total) {
          setWorking({ label: outcome.fake_wait.label, progress: (Date.now() - started) / total });
          await sleep(100 / speed);
        }
        setWorking(null);
      }
      if (outcome.update_sandbox) onPatch(outcome.update_sandbox);
      if (outcome.navigate) navigate(outcome.navigate);
      if (outcome.toast) {
        const show = outcome.toast.type === "success" ? toast.success : outcome.toast.type === "error" ? toast.error : toast.info ?? toast.success;
        show(outcome.toast.text);
      }
      if (outcome.notify) setNotify(outcome.notify);
      if (outcome.modal) {
        setModal(outcome.modal);
        await new Promise<void>((done) => {
          closeModal.current = done;
          if (latest.current.mode === "show_me" && autoplayOn()) setTimeout(done, 2500 / speed);
        });
        setModal(null);
      }
      if (outcome.notify) {
        await sleep((latest.current.mode === "show_me" ? 2500 : 1500) / speed);
        setNotify(null);
      }
    },
    [navigate, onPatch, speed],
  );

  const moveOn = useCallback(
    async (current: Step, target?: string | null) => {
      if (busy.current) return;
      busy.current = true;
      await play(current.after);
      busy.current = false;
      if (latest.current.stepId === current.id) setRun(advance(latest.current, simulation, target));
    },
    [play, setRun, simulation],
  );

  const pick = useCallback(
    async (current: Step, name: string) => {
      if (busy.current) return;
      busy.current = true;
      await play(current.choices?.[name]);
      busy.current = false;
      if (latest.current.stepId === current.id) setRun(choose(latest.current, simulation, name));
    },
    [play, setRun, simulation],
  );

  // "Let me try": only the highlighted thing works, and a wrong click explains why. "Show me" keeps hands off altogether.
  useEffect(() => {
    if (!step) return;
    const guard = (event: Event) => {
      if (!event.isTrusted) return;
      const element = event.target as Element | null;
      if (element?.closest?.("[data-training-ui]")) {
        // A dialog on the page mustn't take a click on the card for a click outside it.
        if (event.type !== "click") event.stopPropagation();
        return;
      }
      const target = tourElement(step.target);
      const insideTarget = Boolean(target && element && target.contains(element));
      const insidePopup = Boolean(element?.closest?.("[data-radix-popper-content-wrapper]"));
      if (!showMe && needsThePage(step) && (insideTarget || insidePopup)) {
        if (event.type === "click" && step.action === "click") void moveOn(step);
        return;
      }
      event.preventDefault();
      event.stopPropagation();
      if (event.type === "click" && !showMe) {
        setRun(wrongClick(latest.current));
        setHint(step.hint ?? (needsThePage(step) ? "Use the highlighted part of the screen." : "Use the buttons on this card."));
      }
    };
    const types = ["pointerdown", "mousedown", "click"];
    types.forEach((type) => window.addEventListener(type, guard, true));
    return () => types.forEach((type) => window.removeEventListener(type, guard, true));
  }, [moveOn, setRun, showMe, step]);

  // "Let me try": what's typed or picked moves the step on.
  useEffect(() => {
    if (!step || showMe || (step.action !== "type" && step.action !== "select")) return;
    const element = tourElement(step.target);
    if (!element) return;
    const onInput = () => {
      const value = fieldValue(element);
      setTyped(value.trim().length > 0);
      if (step.action === "select" && value) void moveOn(step);
    };
    element.addEventListener("input", onInput);
    element.addEventListener("change", onInput);
    return () => {
      element.removeEventListener("input", onInput);
      element.removeEventListener("change", onInput);
    };
  }, [moveOn, rect !== null, showMe, step]); // eslint-disable-line react-hooks/exhaustive-deps

  // A fake wait runs by itself in either mode.
  useEffect(() => {
    if (step?.action !== "wait") return;
    let live = true;
    void (async () => {
      await play({ fake_wait: { seconds: step.seconds ?? 3, label: step.label ?? "Working…" } });
      if (live) void moveOn(step);
    })();
    return () => {
      live = false;
    };
  }, [step?.id]); // eslint-disable-line react-hooks/exhaustive-deps

  // "Show me": a cursor does what a person would, then Next moves on; with autoplay, about three seconds a step.
  useEffect(() => {
    if (!step || !showMe || step.action === "wait" || (step.action === "choose" && !autoplay)) return;
    let live = true;
    void (async () => {
      await sleep((SHOW_ME_PAUSE * (step.target ? 0.6 : 1) * (autoplay ? 1 : 0.4)) / speed);
      if (!live) return;
      const element = tourElement(step.target);
      if (element) {
        const box = element.getBoundingClientRect();
        setCursor({ x: box.left + box.width / 2, y: box.top + box.height / 2 });
        await sleep(600 / speed);
        if (!live) return;
      }
      if (step.action === "click" && element) pressElement(element);
      if (step.action === "type" && element) await typeInto(element, step.value ?? "", 40 / speed);
      if (step.action === "select" && element) pickOption(element, step.value ?? "");
      setCursor(null);
      if (step.action === "choose") {
        const name = Object.keys(step.choices ?? {}).find((choice) => !latest.current.branchesTried.includes(`${step.id}:${choice}`)) ?? Object.keys(step.choices ?? {})[0];
        if (name) void pick(step, name);
        return;
      }
      if (autoplay) void moveOn(step);
      else setShown(true);
    })();
    return () => {
      live = false;
    };
  }, [step?.id, showMe]); // eslint-disable-line react-hooks/exhaustive-deps

  // Autoplay switched on after a step was shown carries on from there.
  useEffect(() => {
    if (step && showMe && autoplay && shown) void moveOn(step);
  }, [autoplay]); // eslint-disable-line react-hooks/exhaustive-deps

  const switchAutoplay = (on: boolean) => {
    keepAutoplay(on);
    setAutoplay(on);
  };

  const other = otherPath(run, simulation);
  if (!step) {
    return createPortal(
      <>
        <ModeBanner onExit={() => onFinish(run, true)} />
        <EndCard simulation={simulation} otherPaths={Boolean(other)} onReplay={() => setRun({ ...startRun(simulation, run.mode), branchesTried: run.branchesTried, wrongClicks: run.wrongClicks, startedAt: run.startedAt })} onOther={() => other && setRun(backToChoice(run, other.stepId))} onDone={() => onFinish(run, true)} />
      </>,
      document.body,
    );
  }
  const index = run.history.length + 1;
  const stranded = missing || (Boolean(step.target) && !rect && needsThePage(step) && missing);
  return createPortal(
    <>
      <ModeBanner onExit={() => onFinish(run, false)} />
      <Spotlight rect={rect} />
      <FakeCursor at={cursor} />
      <InstructionCard rect={rect} position={`Step ${index} of about ${simulation.steps.filter((item) => !item.id.includes("-")).length || simulation.steps.length}`} canBack={run.history.length > 0} onBack={() => setRun(goBack(run))} onSkip={() => setRun(advance(run, simulation))} onExit={() => onFinish(run, false)}
        footer={showMe ? (
          <label className="ml-auto flex items-center gap-1.5 text-fg-muted">
            Autoplay <Switch label="Autoplay" checked={autoplay} onChange={switchAutoplay} />
          </label>
        ) : null}>
        <p className="break-words">{step.text}</p>
        {step.caption ? <p className="break-words text-xs text-fg-muted">{step.caption}</p> : null}
        {step.action === "type" && !showMe ? <p className="text-xs text-fg-muted">Type: {step.value}</p> : null}
        {hint ? <p className="rounded bg-surface-overlay px-2 py-1 text-xs text-fg">{hint}</p> : null}
        {working ? <WorkingBar label={working.label} progress={working.progress} /> : null}
        {notify ? <NotifyPreview notify={notify} /> : null}
        {stranded && needsThePage(step) ? <p className="text-xs text-fg-muted">This part of the screen isn't showing here, so carry on with Next.</p> : null}
        {step.action === "choose" && (!showMe || !autoplay) ? (
          <div className="flex flex-wrap gap-2">
            {Object.entries(step.choices ?? {}).map(([name, choice]) => (
              <Button key={name} size="sm" variant={run.branchesTried.includes(`${step.id}:${name}`) ? "ghost" : "primary"} disabled={Boolean(working)} onClick={() => void pick(step, name)}>
                {choice.label ?? name}
              </Button>
            ))}
          </div>
        ) : null}
        {(showMe ? !autoplay && shown : step.action === "next" || step.action === "jump" || (step.action === "type" && typed) || (stranded && needsThePage(step))) ? (
          <span className="flex justify-end">
            <Button size="sm" variant="primary" disabled={Boolean(working)} onClick={() => void moveOn(step)}>
              Next
            </Button>
          </span>
        ) : null}
      </InstructionCard>
      {modal ? <DummyModal modal={modal} onClose={() => closeModal.current?.()} /> : null}
    </>,
    document.body,
  );
}
