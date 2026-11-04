import { CheckCircle2, MousePointer2, X } from "lucide-react";
import type { CSSProperties, ReactNode } from "react";

import { Button } from "@/shared/ui";
import type { Outcome, Simulation } from "./types";

const UI = { "data-training-ui": "true" };

export function ModeBanner({ onExit }: { onExit: () => void }) {
  return (
    <div {...UI} role="status" className="pointer-events-auto fixed inset-x-0 top-0 z-[10002] flex items-center justify-center gap-3 bg-accent px-3 py-1.5 font-ui text-xs font-medium text-accent-fg">
      <span>Training mode: nothing here is real</span>
      <button type="button" onClick={onExit} className="rounded border border-current px-2 py-0.5 hover:opacity-80">
        Exit
      </button>
    </div>
  );
}

export function Spotlight({ rect }: { rect: DOMRect | null }) {
  if (!rect) return <div aria-hidden className="pointer-events-none fixed inset-0 z-[10000] bg-black/50" />;
  const pad = 4;
  return (
    <div
      aria-hidden
      className="pointer-events-none fixed z-[10000] rounded-md ring-2 ring-accent transition-all duration-200"
      // eslint-disable-next-line no-restricted-syntax -- measured from the page each frame
      style={{ top: rect.top - pad, left: rect.left - pad, width: rect.width + pad * 2, height: rect.height + pad * 2, boxShadow: "0 0 0 9999px rgba(0,0,0,0.5)" }}
    />
  );
}

export function FakeCursor({ at }: { at: { x: number; y: number } | null }) {
  if (!at) return null;
  // eslint-disable-next-line no-restricted-syntax -- it moves to wherever the element is
  return <MousePointer2 aria-hidden className="pointer-events-none fixed z-[10003] size-6 fill-accent text-white transition-all duration-500 ease-out" style={{ left: at.x, top: at.y }} />;
}

const PHONE_CARD_HEIGHT = 260;

/** Below the element if there's room, else above. On a phone it sits along the bottom, or the top if that would cover the element. */
export function placeCard(rect: DOMRect | null): CSSProperties {
  const width = Math.min(360, window.innerWidth - 24);
  if (!rect) return { left: (window.innerWidth - width) / 2, width, top: Math.max(56, window.innerHeight / 2 - 140) };
  if (window.innerWidth < 640) return rect.bottom > window.innerHeight - PHONE_CARD_HEIGHT ? { left: 12, right: 12, top: 44 } : { left: 12, right: 12, bottom: 12 };
  const left = Math.max(12, Math.min(rect.left, window.innerWidth - width - 12));
  const below = rect.bottom + 12;
  if (below + 240 < window.innerHeight) return { left, width, top: below };
  const above = rect.top - 12;
  if (above > 260) return { left, width, bottom: window.innerHeight - above };
  return { left: Math.max(12, Math.min(rect.right + 12, window.innerWidth - width - 12)), width, top: Math.max(44, Math.min(rect.top, window.innerHeight - 260)) };
}

export function InstructionCard({ rect, position, children, onBack, onSkip, onExit, canBack, footer }: { rect: DOMRect | null; position: string; children: ReactNode; onBack: () => void; onSkip: () => void; onExit: () => void; canBack: boolean; footer?: ReactNode }) {
  return (
    // eslint-disable-next-line no-restricted-syntax -- placed beside an element measured from the page
    <div {...UI} role="dialog" aria-label="Training step" className="pointer-events-auto fixed z-[10001] flex max-h-[60vh] flex-col gap-3 overflow-y-auto rounded-lg border border-line bg-surface-floating p-4 font-ui text-sm text-fg shadow-modal" style={placeCard(rect)}>
      <div className="flex items-center justify-between gap-2 text-xs text-fg-muted">
        <span>{position}</span>
        <button type="button" aria-label="Exit" onClick={onExit} className="rounded p-0.5 hover:bg-surface-overlay">
          <X aria-hidden className="size-4" />
        </button>
      </div>
      {children}
      <div className="flex flex-wrap items-center gap-2 border-t border-line-subtle pt-2 text-xs">
        <Button size="sm" variant="ghost" disabled={!canBack} onClick={onBack}>
          Back
        </Button>
        <Button size="sm" variant="ghost" onClick={onSkip}>
          Skip step
        </Button>
        {footer}
      </div>
    </div>
  );
}

export function DummyModal({ modal, onClose }: { modal: { title: string; body: string }; onClose: () => void }) {
  return (
    <div {...UI} className="pointer-events-auto fixed inset-0 z-[10002] flex items-center justify-center bg-black/30 p-4 font-ui">
      <div role="dialog" aria-label={modal.title} className="flex w-full max-w-sm flex-col gap-3 rounded-lg border border-line bg-surface-floating p-5 text-sm text-fg shadow-modal">
        <h2 className="font-semibold">{modal.title}</h2>
        <p className="break-words text-fg-muted">{modal.body}</p>
        <span className="flex justify-end">
          <Button size="sm" variant="primary" onClick={onClose}>
            OK
          </Button>
        </span>
      </div>
    </div>
  );
}

const CHANNEL: Record<string, string> = { bell: "Notification", email: "Email", chat: "Google Chat" };

export function NotifyPreview({ notify }: { notify: NonNullable<Outcome["notify"]> }) {
  return (
    <div className="rounded-md border border-line bg-surface-overlay p-2 text-xs">
      <p className="font-medium text-fg">
        {CHANNEL[notify.channel] ?? "Message"}: {notify.title}
      </p>
      <p className="mt-0.5 break-words text-fg-muted">{notify.body}</p>
    </div>
  );
}

export function WorkingBar({ label, progress }: { label: string; progress: number }) {
  return (
    <div className="flex flex-col gap-1 text-xs text-fg-muted">
      <span>{label}</span>
      <div className="h-1.5 overflow-hidden rounded bg-surface-overlay">
        {/* eslint-disable-next-line no-restricted-syntax -- a running percentage */}
        <div className="h-full bg-accent transition-all duration-200" style={{ width: `${Math.round(progress * 100)}%` }} />
      </div>
    </div>
  );
}

export function EndCard({ simulation, otherPaths, onReplay, onOther, onDone }: { simulation: Simulation; otherPaths: boolean; onReplay: () => void; onOther: () => void; onDone: () => void }) {
  return (
    <div {...UI} className="pointer-events-auto fixed inset-0 z-[10002] flex items-center justify-center bg-black/50 p-4 font-ui">
      <div role="dialog" aria-label={`${simulation.title} finished`} className="flex max-h-[85vh] w-full max-w-md flex-col gap-3 overflow-y-auto rounded-lg border border-line bg-surface-floating p-5 text-sm text-fg shadow-modal">
        <h2 className="flex items-center gap-2 font-semibold">
          <CheckCircle2 aria-hidden className="size-5 shrink-0 text-success" /> {simulation.title}
        </h2>
        <p className="text-fg-muted">{simulation.summary}</p>
        <ul className="flex list-disc flex-col gap-1 pl-5 text-fg">
          {simulation.learned.map((line) => (
            <li key={line}>{line}</li>
          ))}
        </ul>
        <span className="flex flex-wrap justify-end gap-2">
          <Button size="sm" variant="ghost" onClick={onReplay}>
            Replay
          </Button>
          {otherPaths ? (
            <Button size="sm" onClick={onOther}>
              Try the other path
            </Button>
          ) : null}
          <Button size="sm" variant="primary" onClick={onDone}>
            Done
          </Button>
        </span>
      </div>
    </div>
  );
}
