import { useState } from "react";

import type { LibraryItemKind } from "@/shared/api/generated/model";
import { cn } from "@/shared/lib/cn";
import { KINDS } from "./kinds";

const TILE: Record<LibraryItemKind, string> = {
  doc: "bg-tag-blue-bg text-tag-blue-fg",
  slides: "bg-tag-amber-bg text-tag-amber-fg",
  sheet: "bg-tag-green-bg text-tag-green-fg",
  form: "bg-tag-purple-bg text-tag-purple-fg",
  pdf: "bg-tag-red-bg text-tag-red-fg",
  video: "bg-tag-pink-bg text-tag-pink-fg",
  folder: "bg-tag-gray-bg text-tag-gray-fg",
  file: "bg-tag-gray-bg text-tag-gray-fg",
  link: "bg-tag-teal-bg text-tag-teal-fg",
};

/**
 * The item's picture, or its kind's icon on a tinted tile. Drive pictures show only to people
 * whose Google account can open the file, so a picture that won't load falls back to the tile.
 */
export function Thumbnail({ kind, src, className, iconClassName }: { kind: LibraryItemKind; src: string | null | undefined; className?: string; iconClassName?: string }) {
  const [failed, setFailed] = useState<string | null>(null);
  const Icon = KINDS[kind].icon;
  const picture = src && failed !== src ? src : null;
  return (
    <div className={cn("relative grid shrink-0 place-items-center overflow-hidden", picture ? "bg-surface-overlay" : TILE[kind], className)}>
      {picture ? (
        <img src={picture} alt="" loading="lazy" referrerPolicy="no-referrer" onError={() => setFailed(picture)} className="size-full object-cover object-top" />
      ) : (
        <Icon aria-hidden className={cn("size-7 opacity-80", iconClassName)} />
      )}
    </div>
  );
}
