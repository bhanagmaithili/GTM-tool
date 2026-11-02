import { Button } from "@/shared/ui";

/** The footer while a window with words in it is asking whether to close. */
export function GuardFooter({ onDiscard, onKeep }: { onDiscard: () => void; onKeep: () => void }) {
  return (
    <>
      <span className="mr-auto self-center text-sm text-fg-muted">Close and lose what you wrote?</span>
      <Button variant="ghost" onClick={onDiscard}>
        Discard
      </Button>
      <Button variant="primary" onClick={onKeep}>
        Keep writing
      </Button>
    </>
  );
}
