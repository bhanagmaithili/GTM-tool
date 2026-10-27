import { ExternalLink, Link2, MoreHorizontal, Pencil, Pin, PinOff, Trash2 } from "lucide-react";

import type { LibraryItem } from "@/shared/api/generated/model";
import { Button, Menu, MenuContent, MenuItem, MenuSeparator, MenuTrigger } from "@/shared/ui";

export interface ItemHandlers {
  preview: (item: LibraryItem) => void;
  edit: (item: LibraryItem) => void;
  remove: (item: LibraryItem) => void;
  pin: (item: LibraryItem) => void;
  copy: (item: LibraryItem) => void;
  open: (item: LibraryItem) => void;
}

/** Copy link and Open at a click, everything else in the menu. Open to everyone, as the classic Data room was. */
export function ItemActions({ item, on, className }: { item: LibraryItem; on: ItemHandlers; className?: string }) {
  return (
    <div className={className}>
      <Button variant="secondary" size="icon" aria-label={`Copy the link to ${item.title}`} title="Copy link" onClick={() => on.copy(item)}>
        <Link2 />
      </Button>
      <Button variant="secondary" size="icon" aria-label={`Open ${item.title} in a new tab`} title="Open in a new tab" onClick={() => on.open(item)}>
        <ExternalLink />
      </Button>
      <Menu>
        <MenuTrigger asChild>
          <Button variant="secondary" size="icon" aria-label={`More for ${item.title}`}>
            <MoreHorizontal />
          </Button>
        </MenuTrigger>
        <MenuContent>
          <MenuItem onSelect={() => on.edit(item)}>
            <Pencil /> Edit
          </MenuItem>
          <MenuItem onSelect={() => on.pin(item)}>
            {item.pinned ? <PinOff /> : <Pin />} {item.pinned ? "Unpin" : "Pin to the top"}
          </MenuItem>
          <MenuSeparator />
          <MenuItem onSelect={() => on.remove(item)} className="text-danger [&_svg]:text-danger">
            <Trash2 /> Remove
          </MenuItem>
        </MenuContent>
      </Menu>
    </div>
  );
}
