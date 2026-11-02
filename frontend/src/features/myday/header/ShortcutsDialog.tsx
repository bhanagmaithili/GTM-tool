import { Dialog, Kbd } from "@/shared/ui";

const KEYS: [string, string][] = [
  ["j / k", "Move down and up the queue"],
  ["Enter", "Do the row's main thing"],
  ["1 – 4", "Switch tabs"],
  ["c", "Call"],
  ["e", "Email"],
  ["d", "Mark done"],
  ["s", "Snooze until tomorrow"],
  ["?", "These shortcuts"],
];

export function ShortcutsDialog({ onClose }: { onClose: () => void }) {
  return (
    <Dialog open onOpenChange={(open) => !open && onClose()} title="Keyboard shortcuts" description="They're off while you're typing.">
      <ul className="flex flex-col gap-2 text-sm">
        {KEYS.map(([key, what]) => (
          <li key={key} className="flex items-center justify-between gap-3">
            <span className="text-fg">{what}</span>
            <Kbd>{key}</Kbd>
          </li>
        ))}
      </ul>
    </Dialog>
  );
}
