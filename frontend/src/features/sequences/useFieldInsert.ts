import { useCallback, useRef } from "react";

type Typed = HTMLInputElement | HTMLTextAreaElement;
/** A box that keeps its own cursor, such as the message editor. */
type Editing = { focus: () => void; insertAtCursor: (text: string) => void };

/**
 * Fields filled in for each person, inserted where the cursor was in whichever box was used last.
 * `fields` maps each box's name to its value and its setter.
 */
export function useFieldInsert(fields: Record<string, { value: string; set: (next: string) => void }>) {
  const elements = useRef<Record<string, Typed | Editing | null>>({});
  const last = useRef<string>(Object.keys(fields).pop() ?? "");
  const bind = useCallback(
    (name: string) => ({
      ref: (element: Typed | Editing | null) => {
        elements.current[name] = element;
      },
      onFocus: () => {
        last.current = name;
      },
    }),
    [],
  );
  const insert = (key: string) => {
    const name = last.current;
    const field = fields[name];
    if (!field) return;
    const element = elements.current[name];
    const token = `{{${key}}}`;
    if (element && "insertAtCursor" in element) {
      element.insertAtCursor(token);
      return;
    }
    const start = element?.selectionStart ?? field.value.length;
    const end = element?.selectionEnd ?? field.value.length;
    field.set(field.value.slice(0, start) + token + field.value.slice(end));
    // Put the cursor after the field once the new text is in.
    window.requestAnimationFrame(() => {
      element?.focus();
      element?.setSelectionRange(start + token.length, start + token.length);
    });
  };
  return { bind, insert };
}
