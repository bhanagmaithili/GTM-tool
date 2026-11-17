import { Sparkles } from "lucide-react";
import { useState } from "react";

import { Button, Field, Input, Tooltip } from "@/shared/ui";

export const THEME_MAX = 300;

/** Pillar pages only: the owner types her own theme and asks the Marketing agent for ideas that all serve it. The ideas arrive as Suggested; nothing is accepted for her. */
export function ThemeAsk({ disabled, busy, why, onAsk }: { disabled: boolean; busy: boolean; why: string; onAsk: (theme: string) => Promise<void> }) {
  const [theme, setTheme] = useState("");
  const typed = theme.trim();
  return (
    <form
      className="flex max-w-2xl flex-col gap-2 rounded-lg border border-line-subtle bg-surface px-4 py-3"
      onSubmit={(event) => {
        event.preventDefault();
        if (!typed || disabled) return;
        void onAsk(typed).then(() => setTheme(""));
      }}
    >
      <Field label="Suggest for my theme" hint="Type the theme you have in mind. Every idea the Marketing agent brings back serves it.">
        <Input value={theme} maxLength={THEME_MAX} disabled={disabled} onChange={(event) => setTheme(event.target.value)} placeholder="Why services teams lose margin in implementation" />
      </Field>
      <div className="flex items-center gap-2">
        <Tooltip content={why}>
          <span>
            <Button size="sm" type="submit" disabled={disabled || !typed} loading={busy}>
              <Sparkles /> Suggest for this theme
            </Button>
          </span>
        </Tooltip>
      </div>
    </form>
  );
}
