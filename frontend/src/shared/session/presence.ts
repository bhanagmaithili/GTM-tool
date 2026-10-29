import { useEffect } from "react";

import { recordHeartbeat } from "@/shared/api/generated/me/me";
import { useMe } from "./me";

const BEAT = 60_000;
const ACTIVE_FOR = 5 * 60_000;
const TOUCHES = ["pointerdown", "pointermove", "keydown", "wheel"] as const;

/**
 * Tells the server the app is open, once a minute, and whether you did anything in the last five minutes: that is how
 * Settings › Team shows who is active, idle or out. It says nothing about what you did. Viewing as someone sends nothing.
 */
export function usePresenceHeartbeat() {
  const { data: me } = useMe();
  const off = !me || Boolean(me.impersonated_by);
  useEffect(() => {
    if (off) return;
    let last = Date.now();
    const touch = () => {
      last = Date.now();
    };
    const send = () => {
      const active = document.visibilityState === "visible" && Date.now() - last < ACTIVE_FOR;
      recordHeartbeat({ active }).catch(() => undefined);
    };
    const onVisible = () => {
      if (document.visibilityState === "visible") {
        touch();
        send();
      }
    };
    TOUCHES.forEach((name) => window.addEventListener(name, touch, { passive: true }));
    document.addEventListener("visibilitychange", onVisible);
    send();
    const timer = window.setInterval(send, BEAT);
    return () => {
      window.clearInterval(timer);
      TOUCHES.forEach((name) => window.removeEventListener(name, touch));
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, [off]);
}
