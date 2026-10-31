/** A simulation as it's written in /training/simulations/<id>.json (spec 32.2). */
export type StepAction = "click" | "type" | "select" | "choose" | "next" | "wait" | "jump";

export interface SandboxPatch {
  /** Replace what a read returns, by API path. Merged over what its schema says it holds. */
  set?: Record<string, unknown>;
  /** Named reads go back to how the sandbox file has them. */
  reset?: string[];
}

export interface Outcome {
  toast?: { type: "success" | "info" | "error"; text: string };
  modal?: { title: string; body: string };
  navigate?: string;
  open_panel?: string;
  update_sandbox?: SandboxPatch;
  notify?: { channel: "bell" | "email" | "chat"; title: string; body: string };
  fake_wait?: { seconds: number; label: string };
  type_text?: { target: string; text: string };
  then?: string;
}

export interface Step {
  id: string;
  /** Goes here first. */
  route?: string;
  /** A data-tour name. A step with none is a card in the middle of the screen. */
  target?: string;
  text: string;
  action: StepAction;
  /** What `type` types, and what `select` picks. */
  value?: string;
  seconds?: number;
  label?: string;
  caption?: string;
  after?: Outcome;
  choices?: Record<string, Outcome & { label?: string }>;
  /** Where to go after this one. "end" finishes; otherwise it's the next in the file. */
  next?: string;
  hint?: string;
}

export interface Simulation {
  id: string;
  title: string;
  personas: string[];
  feature: string;
  spec_sections: string[];
  release: string;
  version: string;
  duration_min: number;
  sandbox: string;
  /** Pages this teaches, for the "?" button and the required banner. */
  routes: string[];
  summary: string;
  learned: string[];
  steps: Step[];
}

export type Mode = "show_me" | "let_me_try";

export interface SandboxFile {
  /** Who the screens think you are while it runs. */
  me?: Record<string, unknown>;
  reads?: Record<string, unknown>;
  writes?: Record<string, unknown>;
}
