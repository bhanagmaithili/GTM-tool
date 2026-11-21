const TYPES = ["image/png", "image/jpeg", "image/webp", "application/pdf"];
export const MAX = 5 * 1024 * 1024;
export const MAX_FILES = 10;

export function sizeWords(bytes: number): string {
  if (bytes >= 1024 * 1024) return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
  if (bytes >= 1024) return `${Math.round(bytes / 1024)} KB`;
  return `${bytes} B`;
}

/** What is wrong with a file before it is sent, in plain words (the server checks the real type again). */
export function refusal(file: File, have: number): string | null {
  if (have >= MAX_FILES) return `A piece holds at most ${MAX_FILES} files. Remove one first.`;
  if (file.size > MAX) return `${file.name} is over 5 MB. Make it smaller and try again.`;
  if (file.type && !TYPES.includes(file.type)) return `${file.name}: only a PNG, JPEG or WebP image or a PDF can be attached.`;
  return null;
}
