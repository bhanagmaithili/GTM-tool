import { File, FileSpreadsheet, FileText, FileType2, Folder, Link2, ListChecks, Presentation, Video, type LucideIcon } from "lucide-react";

import type { LibraryItemKind } from "@/shared/api/generated/model";

/** How each kind of link reads and looks, from what the server worked out of the URL. */
export const KINDS: Record<LibraryItemKind, { label: string; icon: LucideIcon }> = {
  doc: { label: "Google Doc", icon: FileText },
  slides: { label: "Google Slides", icon: Presentation },
  sheet: { label: "Google Sheet", icon: FileSpreadsheet },
  form: { label: "Google Form", icon: ListChecks },
  pdf: { label: "PDF", icon: FileType2 },
  video: { label: "Video", icon: Video },
  folder: { label: "Drive folder", icon: Folder },
  file: { label: "Drive file", icon: File },
  link: { label: "Web page", icon: Link2 },
};
