import { restoreSuggestion } from "@/shared/api/generated/faqs/faqs";
import type { FaqPage, IgnoredRead } from "@/shared/api/generated/model";
import { formatShortDay } from "@/shared/lib/format";
import { Button } from "@/shared/ui";
import { SettingsCard } from "@/features/settings/ui/SettingsCard";

type Run = (task: () => Promise<FaqPage>, done: string) => Promise<void>;

/** What it is, where it came from and who ignored it when: a kind and dates, never a company or a name of who was asked. */
const noteOf = (item: IgnoredRead) =>
  `${item.kind}${item.source_at ? `, ${formatShortDay(item.source_at)}` : ""}. Suggested ${formatShortDay(item.suggested_at)}. Ignored${item.ignored_at ? ` ${formatShortDay(item.ignored_at)}` : ""}${item.ignored_by ? ` by ${item.ignored_by}` : ""}.`;

/** The suggestions that were ignored, kept so none is lost. Putting one back sends it to Suggestions; the CRM never suggests an ignored question again by itself. */
export function IgnoredTab({ view, busy, run }: { view: FaqPage; busy: boolean; run: Run }) {
  return (
    <SettingsCard tour="faqs-ignored" title="Ignored" description="Suggestions someone ignored. They stay here with where they came from and who ignored them, and the CRM won't suggest them again. Put one back if it was a mistake.">
      {(view.ignored ?? []).length === 0 ? <p className="px-4 py-3 text-sm text-fg-muted">Nothing has been ignored.</p> : null}
      {(view.ignored ?? []).map((item) => (
        <div key={item.id} className="flex flex-wrap items-start justify-between gap-3 px-4 py-3">
          <div className="min-w-0 flex-1 basis-72">
            <p className="text-sm font-medium text-fg">{item.question}</p>
            {item.proposed_answer ? <p className="mt-0.5 whitespace-pre-wrap text-sm text-fg-muted">{item.proposed_answer}</p> : null}
            <p className="mt-1 text-xs text-fg-muted" data-testid="ignored-note">{noteOf(item)}</p>
          </div>
          <Button size="sm" variant="ghost" disabled={busy} onClick={() => void run(() => restoreSuggestion(item.id), "Put back in Suggestions")}>
            Put back
          </Button>
        </div>
      ))}
    </SettingsCard>
  );
}
