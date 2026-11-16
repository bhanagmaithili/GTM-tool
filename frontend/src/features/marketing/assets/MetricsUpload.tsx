import { Upload } from "lucide-react";
import { useRef, useState } from "react";

import { Button, Field, Input, Select } from "@/shared/ui";
import { useUploadMetrics, type MetricUploadResult } from "./metricsApi";

const SOURCES = [
  { value: "", label: "Detect from the file" },
  { value: "search_console", label: "Search Console pages" },
  { value: "linkedin", label: "LinkedIn analytics" },
];

/** Upload a Search Console pages or LinkedIn analytics CSV: preview the matches first, then save. Rows with no asset are listed, never dropped. */
export function MetricsUpload() {
  const upload = useUploadMetrics();
  const input = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [source, setSource] = useState("");
  const [week, setWeek] = useState("");
  const [result, setResult] = useState<MetricUploadResult | null>(null);
  const [problem, setProblem] = useState<string | null>(null);

  const send = (preview: boolean, chosen: File | null = file) => {
    if (!chosen) return;
    setProblem(null);
    upload.mutate(
      { file: chosen, source: source || undefined, weekStart: week || undefined, preview },
      {
        onSuccess: setResult,
        onError: (error) => setProblem(error instanceof Error ? error.message : "That upload did not work."),
      },
    );
  };

  const choose = (picked: File | undefined) => {
    if (!picked) return;
    setFile(picked);
    setResult(null);
    send(true, picked);
  };

  return (
    <div className="space-y-3 border-t border-line-subtle p-4 text-sm" aria-label="Metrics upload">
      <div className="grid gap-3 md:grid-cols-[1fr_1fr_auto] md:items-end">
        <Field label="Kind of file">
          <Select value={source} onChange={(event) => setSource(event.target.value)}>
            {SOURCES.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </Select>
        </Field>
        <Field label="Week it covers (only if the file has no dates)">
          <Input type="date" value={week} onChange={(event) => setWeek(event.target.value)} />
        </Field>
        <>
          <input ref={input} type="file" accept=".csv,text/csv" hidden aria-label="Metrics file" onChange={(event) => choose(event.target.files?.[0])} />
          <Button size="sm" onClick={() => input.current?.click()} disabled={upload.isPending}>
            <Upload /> Choose file
          </Button>
        </>
      </div>
      {problem ? (
        <p role="alert" className="text-danger">
          {problem}
        </p>
      ) : null}
      {result ? (
        <div className="space-y-2" aria-label="Upload result">
          <p>
            {result.preview ? "Preview of " : "Saved "}
            {result.file_name}: {result.matched} of {result.rows_total} rows match an asset
            {result.weeks.length ? `, week of ${result.weeks.join(", ")}` : ""}. {result.unmatched.length ? `${result.unmatched.length} listed below.` : ""}
          </p>
          {result.unmatched.length ? (
            <ul className="list-disc pl-5 text-fg-muted">
              {result.unmatched.map((row) => (
                <li key={`${row.line}-${row.kind}`}>
                  Line {row.line}
                  {row.url ? ` (${row.url})` : ""}: {row.reason}
                </li>
              ))}
            </ul>
          ) : null}
          {result.preview ? (
            <Button size="sm" variant="primary" onClick={() => send(false)} disabled={upload.isPending || !result.matched}>
              Save these numbers
            </Button>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}
