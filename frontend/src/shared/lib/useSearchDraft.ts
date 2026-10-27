import { useEffect, useRef, useState } from "react";

/**
 * A list's search box: the text shows as typed and is committed (usually to
 * the URL) once typing pauses. It follows the committed value when that
 * changes elsewhere (Back, Clear) without trimming what's being typed.
 */
export function useSearchDraft(committed: string, commit: (value: string) => void, delay = 250): [string, (value: string) => void] {
  const [draft, setDraft] = useState(committed);
  const latest = useRef(commit);
  const timer = useRef<number | undefined>(undefined);

  useEffect(() => {
    latest.current = commit;
  }, [commit]);
  useEffect(() => () => window.clearTimeout(timer.current), []);
  useEffect(() => setDraft((current) => (current.trim() === committed ? current : committed)), [committed]);

  const change = (value: string) => {
    setDraft(value);
    window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => latest.current(value.trim()), delay);
  };
  return [draft, change];
}
