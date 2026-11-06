import { useEffect, useState } from "react";

import { getGetFeedbackAttachmentUrl } from "@/shared/api/generated/feedback/feedback";
import { apiBlob } from "@/shared/api/http";

export const MAX_FILES = 5;
export const MAX_IMAGE_BYTES = 10 * 1024 * 1024;
export const MAX_VIDEO_BYTES = 45 * 1024 * 1024;
export const ACCEPT = "image/png,image/jpeg,image/webp,video/mp4,video/webm,video/quicktime,.mov";
const IMAGE = /^image\/(png|jpeg|webp)$/;
const VIDEO = /^video\/(mp4|webm|quicktime)$/;

export function megabytes(bytes: number): string {
  return `${bytes < 1024 * 1024 ? Math.max(1, Math.round(bytes / 1024)) + " KB" : (bytes / (1024 * 1024)).toFixed(1) + " MB"}`;
}

/** Why a file can't be attached, or null. The server checks the file's first bytes again; this just spares a failed upload. */
export function problemWith(file: File): string | null {
  const type = file.type || (file.name.toLowerCase().endsWith(".mov") ? "video/quicktime" : "");
  if (IMAGE.test(type)) return file.size > MAX_IMAGE_BYTES ? `${file.name} is over 10 MB. Crop it, or attach a smaller one.` : null;
  if (VIDEO.test(type)) return file.size > MAX_VIDEO_BYTES ? `${file.name} is over 45 MB. Record a shorter one.` : null;
  return `${file.name} isn't a screenshot (png, jpg, webp) or a recording (mp4, webm, mov).`;
}

export function isVideo(file: File): boolean {
  return VIDEO.test(file.type) || file.name.toLowerCase().endsWith(".mov");
}

/** A file from the server, fetched with the session (an <img> can't send it) and kept as an object URL while it's shown. */
export function useAttachmentUrl(feedbackId: string, attachmentId: string, enabled = true): { url: string | null; failed: boolean } {
  const [state, setState] = useState<{ url: string | null; failed: boolean }>({ url: null, failed: false });
  useEffect(() => {
    if (!enabled) return;
    let made: string | null = null;
    let cancelled = false;
    apiBlob(getGetFeedbackAttachmentUrl(feedbackId, attachmentId))
      .then((blob) => {
        if (cancelled) return;
        made = URL.createObjectURL(blob);
        setState({ url: made, failed: false });
      })
      .catch(() => !cancelled && setState({ url: null, failed: true }));
    return () => {
      cancelled = true;
      if (made) URL.revokeObjectURL(made);
    };
  }, [feedbackId, attachmentId, enabled]);
  return state;
}
