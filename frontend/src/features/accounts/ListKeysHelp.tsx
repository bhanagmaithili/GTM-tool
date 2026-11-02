import { Dialog } from "@/shared/ui";

const KEYS: [string, string][] = [
  ["/", "Search"],
  ["j / k", "Move down and up the list"],
  ["Enter", "Open the account"],
  ["x", "Select the row"],
  ["1 to 5", "Switch view"],
  ["?", "Show this list"],
];

/** The list's keyboard shortcuts, off while you type. */
export function ListKeysHelp({ onClose }: { onClose: () => void }) {
  return (
    <Dialog open onOpenChange={(open) => !open && onClose()} title="Keyboard shortcuts">
      <dl className="grid grid-cols-[auto_minmax(0,1fr)] items-center gap-x-4 gap-y-2 text-sm">
        {KEYS.map(([keys, what]) => (
          <div key={keys} className="contents">
            <dt>
              <kbd className="rounded border border-line bg-surface-raised px-1.5 py-0.5 text-xs text-fg-muted">{keys}</kbd>
            </dt>
            <dd className="text-fg">{what}</dd>
          </div>
        ))}
      </dl>
    </Dialog>
  );
}
