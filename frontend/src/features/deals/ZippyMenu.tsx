import { Sparkles } from "lucide-react";

import { useZippy } from "@/app/shell/legacy";
import type { DealDetail, DealOptions } from "@/shared/api/generated/model";
import { money } from "@/shared/lib/money";
import { Button, Menu, MenuContent, MenuItem, MenuLabel, MenuTrigger } from "@/shared/ui";

/** "Create with Zippy": a proposal, NDA, ROI analysis or deck, started from the deal's facts. */
export function ZippyMenu({ deal, options }: { deal: DealDetail; options: DealOptions | undefined }) {
  const { setOpen, setActiveConversationId, setPendingMessage } = useZippy();
  const documents = options?.zippy_documents ?? [];
  if (!documents.length) return null;

  const stage = options?.stages.find((s) => s.id === deal.stage)?.label ?? deal.stage;
  const start = (template: string) => {
    const request = template
      .replace(/\{account\}/g, deal.account?.name ?? "this account")
      .replace(/\{stage\}/g, stage)
      .replace(/\{ae\}/g, deal.owner?.name ?? "unassigned")
      .replace(/\{value\}/g, deal.value !== null ? money(deal.value, deal.currency) : "not set");
    // A fresh conversation, so the request isn't buried in an unrelated thread.
    setActiveConversationId(null);
    setPendingMessage(request);
    setOpen(true);
  };

  return (
    <Menu>
      <MenuTrigger asChild>
        <Button size="sm" variant="secondary">
          <Sparkles /> Create with Zippy
        </Button>
      </MenuTrigger>
      <MenuContent>
        <MenuLabel>Draft for {deal.account?.name ?? "this deal"}</MenuLabel>
        {documents.map((document) => (
          <MenuItem key={document.value} onSelect={() => start(document.hint ?? document.label)}>
            {document.label}
          </MenuItem>
        ))}
      </MenuContent>
    </Menu>
  );
}
