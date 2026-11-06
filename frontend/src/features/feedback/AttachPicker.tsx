import { Film, Paperclip, X } from "lucide-react";
import { useEffect, useRef, useState, type ClipboardEvent, type DragEvent } from "react";

import { cn } from "@/shared/lib/cn";
import { Button } from "@/shared/ui";
import { ACCEPT, MAX_FILES, isVideo, megabytes, problemWith } from "./attachments";

function Preview({ file }: { file: File }) {
  const [url, setUrl] = useState<string | null>(null);
  useEffect(() => {
    if (isVideo(file)) return;
    const made = URL.createObjectURL(file);
    setUrl(made);
    return () => URL.revokeObjectURL(made);
  }, [file]);
  return (
    <span className="grid size-10 shrink-0 place-items-center overflow-hidden rounded border border-line bg-surface-raised text-fg-muted">
      {isVideo(file) ? <Film aria-hidden className="size-4" /> : url ? <img src={url} alt="" className="size-full object-cover" /> : null}
    </span>
  );
}

/** What's to go with the feedback: drag files in, paste a screenshot, or pick them. Up to 5, checked before anything is sent. */
export function AttachPicker({ files, onChange, disabled }: { files: File[]; onChange: (files: File[]) => void; disabled?: boolean }) {
  const input = useRef<HTMLInputElement>(null);
  const [over, setOver] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  const add = (found: File[]) => {
    const kept: File[] = [];
    let said: string | null = null;
    for (const file of found) {
      const why = problemWith(file) ?? (files.length + kept.length >= MAX_FILES ? `Up to ${MAX_FILES} files. ${file.name} wasn't added.` : null);
      if (why) said = why;
      else kept.push(file);
    }
    setProblem(said);
    if (kept.length) onChange([...files, ...kept]);
  };
  const dropped = (event: DragEvent) => {
    event.preventDefault();
    setOver(false);
    if (!disabled) add([...event.dataTransfer.files]);
  };
  // A screenshot on the clipboard is a file in the paste.
  const pasted = (event: ClipboardEvent) => {
    const images = [...event.clipboardData.files].filter((file) => file.type.startsWith("image/"));
    if (images.length && !disabled) {
      event.preventDefault();
      add(images);
    }
  };

  return (
    <div
      onPaste={pasted}
      onDragOver={(event) => {
        event.preventDefault();
        setOver(true);
      }}
      onDragLeave={() => setOver(false)}
      onDrop={dropped}
      className={cn("flex flex-col gap-2 rounded-lg border border-dashed px-3 py-2 text-xs text-fg-muted", over ? "border-accent bg-accent-soft" : "border-line")}
    >
      <div className="flex flex-wrap items-center gap-2">
        <Button size="sm" disabled={disabled || files.length >= MAX_FILES} onClick={() => input.current?.click()}>
          <Paperclip aria-hidden /> Attach screenshots or a recording
        </Button>
        <span>Drag them here, paste a screenshot, or pick files. Up to {MAX_FILES}.</span>
        <input
          ref={input}
          type="file"
          multiple
          accept={ACCEPT}
          aria-label="Attach screenshots or a recording"
          className="sr-only"
          onChange={(event) => {
            add([...(event.target.files ?? [])]);
            event.target.value = "";
          }}
        />
      </div>
      {problem ? (
        <p role="alert" className="text-danger">
          {problem}
        </p>
      ) : null}
      {files.length ? (
        <ul className="flex flex-col gap-1.5">
          {files.map((file, index) => (
            <li key={`${file.name}-${index}`} className="flex items-center gap-2">
              <Preview file={file} />
              <span className="min-w-0 flex-1 truncate text-fg">{file.name}</span>
              <span className="tabular-nums">{megabytes(file.size)}</span>
              <Button size="icon" variant="ghost" aria-label={`Remove ${file.name}`} disabled={disabled} onClick={() => onChange(files.filter((_, at) => at !== index))}>
                <X aria-hidden />
              </Button>
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}
