import { Plus, Sparkles } from "lucide-react";
import { useState } from "react";

import { Button, Field, Input } from "@/shared/ui";

export const THEME_MAX = 300;

/** ONE box to ask the Marketing agent for ideas: leave the theme empty for general ideas, or type a theme and every idea serves it (same slot, marketing.intel_suggest). "Already working" arrives as a banner, not an error. */
export function GetIdeasBox({ disabled, busy, hint, error, running, notice, canAdd, onAsk, onAdd }: { disabled: boolean; busy: boolean; hint: string; error: string | null; running: boolean; notice: string | null; canAdd: boolean; onAsk: (theme?: string) => Promise<void>; onAdd: () => void }) {
  const [theme, setTheme] = useState("");
  const typed = theme.trim();
  const blocked = disabled || running;
  return (
    <section aria-label="Get ideas" className="flex flex-col gap-2 rounded-lg border border-line-subtle bg-surface px-4 py-3">
      <form
        className="flex flex-col gap-2"
        onSubmit={(event) => {
          event.preventDefault();
          if (blocked) return;
          void onAsk(typed || undefined).then(() => setTheme(""));
        }}
      >
        <Field label="Theme (optional)" hint="Type a theme and every idea the Marketing agent brings back serves it. Leave it empty for ideas on the channel itself.">
          <Input value={theme} maxLength={THEME_MAX} disabled={disabled} onChange={(event) => setTheme(event.target.value)} placeholder="Why services teams lose margin in implementation" />
        </Field>
        <div className="flex flex-wrap items-center gap-2">
          <Button size="sm" variant="primary" type="submit" disabled={blocked} loading={busy}>
            <Sparkles /> Get ideas
          </Button>
          <Button size="sm" type="button" disabled={!canAdd} onClick={onAdd}>
            <Plus /> Add my own
          </Button>
        </div>
        <p className="text-sm text-fg-muted">{hint}</p>
        {error ? <p role="alert" className="text-sm text-danger">{error}</p> : null}
      </form>
      {running || notice ? (
        <p role="status" className="rounded-md bg-surface-raised px-3 py-2 text-sm">
          {running ? "The Marketing agent is already working on ideas for this channel. They arrive in To review." : notice}
        </p>
      ) : null}
    </section>
  );
}
