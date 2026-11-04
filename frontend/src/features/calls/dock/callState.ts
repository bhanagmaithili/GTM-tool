/*
 * What the docked Aircall phone shows about the call, from the SDK's events. Aircall sends call_end_ringtone only for incoming
 * calls, with answered | disconnected | refused (the old softphone checked "no_answer"/"busy", which never come).
 */

export type CallStatus = "idle" | "ringing" | "answered" | "ended";

export interface CallState {
  status: CallStatus;
  number: string | null;
  incoming: boolean;
  startedAt: number | null;
}

export type DockEvent =
  | { type: "incoming_call"; from?: string }
  | { type: "outgoing_call"; to?: string }
  | { type: "outgoing_answered" }
  | { type: "call_end_ringtone"; answer_status?: string }
  | { type: "call_ended" }
  | { type: "reset" };

export const IDLE: CallState = { status: "idle", number: null, incoming: false, startedAt: null };

export function nextCall(state: CallState, event: DockEvent, now: number): CallState {
  switch (event.type) {
    case "incoming_call":
      return { status: "ringing", number: event.from ?? null, incoming: true, startedAt: null };
    case "outgoing_call":
      return { status: "ringing", number: event.to ?? state.number, incoming: false, startedAt: null };
    case "outgoing_answered":
      return { ...state, status: "answered", startedAt: now };
    case "call_end_ringtone":
      if (event.answer_status === "answered") return { ...state, status: "answered", startedAt: now };
      return event.answer_status === "disconnected" || event.answer_status === "refused" ? { ...state, status: "ended" } : state;
    case "call_ended":
      return { ...state, status: "ended" };
    case "reset":
      return state.status === "ended" ? IDLE : state;
  }
}

export function clock(seconds: number): string {
  const whole = Math.max(0, Math.floor(seconds));
  return `${String(Math.floor(whole / 60)).padStart(2, "0")}:${String(whole % 60).padStart(2, "0")}`;
}
