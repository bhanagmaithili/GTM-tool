import type { ProspectOptions } from "@/shared/api/generated/model";
import { Dialog } from "@/shared/ui";
import { ProspectHistory } from "../ProspectHistory";

/** Who changed which field, and when. */
export function HistorySheet({ prospectId, options, onClose }: { prospectId: string; options: ProspectOptions | undefined; onClose: () => void }) {
  return (
    <Dialog open side="right" onOpenChange={(open) => !open && onClose()} title="Change history">
      <ProspectHistory prospectId={prospectId} options={options} />
    </Dialog>
  );
}
