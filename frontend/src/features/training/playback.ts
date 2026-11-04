/** What "Show me" does on the page: real events on real elements, so the screens behave as they do for a person. */
export function tourElement(name: string | undefined): HTMLElement | null {
  return name ? document.querySelector<HTMLElement>(`[data-tour="${name}"]`) : null;
}

export function pressElement(wrapper: HTMLElement): void {
  // A highlighted group of buttons means its first one.
  const element = wrapper.matches("button, a, input, select, textarea") ? wrapper : (wrapper.querySelector<HTMLElement>("button") ?? wrapper);
  const options = { bubbles: true, cancelable: true, view: window, button: 0 };
  element.dispatchEvent(new PointerEvent("pointerdown", { ...options, pointerType: "mouse" }));
  element.dispatchEvent(new MouseEvent("mousedown", options));
  element.dispatchEvent(new PointerEvent("pointerup", { ...options, pointerType: "mouse" }));
  element.dispatchEvent(new MouseEvent("mouseup", options));
  element.click();
}

function fieldIn(element: HTMLElement): HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement | null {
  if (element instanceof HTMLInputElement || element instanceof HTMLTextAreaElement || element instanceof HTMLSelectElement) return element;
  return element.querySelector("input, textarea, select");
}

function setNative(field: HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement, value: string): void {
  const prototype = field instanceof HTMLTextAreaElement ? HTMLTextAreaElement.prototype : field instanceof HTMLSelectElement ? HTMLSelectElement.prototype : HTMLInputElement.prototype;
  Object.getOwnPropertyDescriptor(prototype, "value")?.set?.call(field, value);
  field.dispatchEvent(new Event(field instanceof HTMLSelectElement ? "change" : "input", { bubbles: true }));
}

export function fieldValue(element: HTMLElement | null): string {
  return element ? (fieldIn(element)?.value ?? "") : "";
}

export function pickOption(element: HTMLElement, value: string): void {
  const field = fieldIn(element);
  if (field) setNative(field, value);
}

/** A character at a time, so it reads as typing. */
export async function typeInto(element: HTMLElement, text: string, perCharacter: number): Promise<void> {
  const field = fieldIn(element);
  if (!field) return;
  field.focus();
  if (perCharacter <= 0) {
    setNative(field, text);
    return;
  }
  for (let end = 1; end <= text.length; end += 1) {
    setNative(field, text.slice(0, end));
    await new Promise((done) => setTimeout(done, perCharacter));
  }
}

/** Tests and QA can run these faster than a person would watch them. */
export function speedFactor(): number {
  try {
    const stored = Number(window.localStorage.getItem("crm.training.speed"));
    return stored > 0 ? stored : 1;
  } catch {
    return 1;
  }
}

const AUTOPLAY = "crm.training.autoplay";

/** "Show me" waits for Next on every step unless the person has switched autoplay on (spec 53.7). Kept per browser. */
export function autoplayOn(): boolean {
  try {
    return window.localStorage.getItem(AUTOPLAY) === "on";
  } catch {
    return false;
  }
}

export function keepAutoplay(on: boolean): void {
  try {
    if (on) window.localStorage.setItem(AUTOPLAY, "on");
    else window.localStorage.removeItem(AUTOPLAY);
  } catch {
    // Private windows: it lasts for this run only.
  }
}
