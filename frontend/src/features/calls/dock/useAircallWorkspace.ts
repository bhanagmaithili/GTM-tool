import type AircallWorkspace from "aircall-everywhere";
import { useEffect, useRef, useState } from "react";

import { registerDock, sameNumber } from "./bridge";
import { IDLE, nextCall, type CallState, type DockEvent } from "./callState";

const text = (value: unknown): string | undefined => (value == null ? undefined : String(value));

/**
 * Aircall Workspace in the dock (Aircall Everywhere SDK): loaded once, signed in by the rep inside it, and registered for the Call
 * button. The SDK is imported only here, so reps without Aircall never download it.
 */
export function useAircallWorkspace(containerId: string, onOpen: () => void) {
  const [signedIn, setSignedIn] = useState(false);
  const [failed, setFailed] = useState(false);
  const [call, setCall] = useState<CallState>(IDLE);
  const sdk = useRef<AircallWorkspace | null>(null);
  const signed = useRef(false);
  const waiters = useRef(new Set<() => void>());
  const outgoing = useRef<((info: Record<string, unknown>) => void) | null>(null);
  const opener = useRef(onOpen);
  opener.current = onOpen;

  useEffect(() => {
    let live = true;
    let reset: ReturnType<typeof setTimeout> | undefined;
    const apply = (event: DockEvent) => setCall((state) => nextCall(state, event, Date.now()));
    const signIn = (on: boolean) => {
      signed.current = on;
      setSignedIn(on);
      if (on) waiters.current.forEach((wake) => wake());
    };
    import("aircall-everywhere")
      .then(({ default: Workspace }) => {
        if (!live) return;
        const phone = new Workspace({ domToLoadWorkspace: `#${containerId}`, size: "big", debug: false, onLogin: () => signIn(true), onLogout: () => signIn(false) });
        phone.on("incoming_call", (info) => {
          clearTimeout(reset);
          apply({ type: "incoming_call", from: text(info?.from) });
          opener.current();
        });
        phone.on("outgoing_call", (info) => {
          clearTimeout(reset);
          apply({ type: "outgoing_call", to: text(info?.to) });
          outgoing.current?.(info ?? {});
        });
        phone.on("outgoing_answered", () => apply({ type: "outgoing_answered" }));
        phone.on("call_end_ringtone", (info) => apply({ type: "call_end_ringtone", answer_status: text(info?.answer_status) }));
        phone.on("call_ended", () => {
          apply({ type: "call_ended" });
          clearTimeout(reset);
          reset = setTimeout(() => apply({ type: "reset" }), 3000);
        });
        phone.isLoggedIn((on) => live && signIn(on));
        sdk.current = phone;
      })
      .catch(() => live && setFailed(true));
    return () => {
      live = false;
      clearTimeout(reset);
      sdk.current = null;
      document.getElementById(containerId)?.replaceChildren();
    };
  }, [containerId]);

  useEffect(() => {
    if (failed) return;
    registerDock({
      signedIn: () => signed.current,
      open: () => opener.current(),
      whenSignedIn: (ms) =>
        signed.current
          ? Promise.resolve(true)
          : new Promise((resolve) => {
              const wake = () => {
                clearTimeout(timer);
                waiters.current.delete(wake);
                resolve(true);
              };
              const timer = setTimeout(() => {
                waiters.current.delete(wake);
                resolve(false);
              }, ms);
              waiters.current.add(wake);
            }),
      dial: (number, onCallId) =>
        new Promise((resolve) => {
          const phone = sdk.current;
          if (!phone || !signed.current) return resolve(false);
          // Aircall's id for this call comes with outgoing_call, so its reports join the CRM's dial exactly.
          const stop = setTimeout(() => (outgoing.current = null), 60_000);
          outgoing.current = (info) => {
            if (!sameNumber(text(info.to), number)) return;
            clearTimeout(stop);
            outgoing.current = null;
            if (info.call_id != null) onCallId(String(info.call_id));
          };
          phone.send("dial_number", { phone_number: number.replace(/[^\d+]/g, "") }, (ok) => {
            if (!ok) {
              clearTimeout(stop);
              outgoing.current = null;
            }
            resolve(ok);
          });
        }),
    });
    return () => registerDock(null);
  }, [failed]);

  return { signedIn, failed, call };
}
