import { forwardRef, lazy, Suspense, useImperativeHandle, useRef } from "react";

import { Textarea } from "./form";

/** When the editor can't load, such as an old tab after a deploy: they can still write, in the stored form. */
const PlainBox = forwardRef<MessageEditorHandle, MessageEditorProps>(function PlainBox({ id, value, onChange, onBlur, readOnly, minRows = 8, "aria-label": label, "data-tour": tour }, ref) {
  const box = useRef<HTMLTextAreaElement>(null);
  useImperativeHandle(ref, () => ({ focus: () => box.current?.focus(), insertAtCursor: (text) => onChange(`${value}${text}`) }), [onChange, value]);
  return <Textarea ref={box} id={id} aria-label={label} data-tour={tour} rows={minRows} value={value} readOnly={readOnly} onBlur={onBlur} onChange={(event) => onChange(event.target.value)} />;
});

const MessageEditorCore = lazy(() => import("./MessageEditorCore").catch(() => ({ default: PlainBox })));

export interface MessageEditorHandle {
  focus: () => void;
  /** Where the cursor is, for a merge field. */
  insertAtCursor: (text: string) => void;
}

export interface MessageEditorProps {
  id?: string;
  value: string;
  onChange: (next: string) => void;
  onBlur?: () => void;
  readOnly?: boolean;
  minRows?: number;
  "aria-label"?: string;
  "data-tour"?: string;
  className?: string;
}

/** Where a person writes an email: bold, links and lists, kept as the stored form. It loads when it's needed, since most pages have no message to write. */
export const MessageEditor = forwardRef<MessageEditorHandle, MessageEditorProps>(function MessageEditor(props, ref) {
  return (
    <Suspense fallback={<Textarea readOnly rows={props.minRows ?? 8} value={props.value} aria-label={props.value ? undefined : "Loading the editor"} />}>
      <MessageEditorCore ref={ref} {...props} />
    </Suspense>
  );
});
