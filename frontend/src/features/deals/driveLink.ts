/** Drive's file id from a share link: /file/d/<id>/, /document/d/<id>/, or ?id=<id>. */
export function driveFileId(link: string): string | null {
  const match = /\/d\/([\w-]{10,})/.exec(link) ?? /[?&]id=([\w-]{10,})/.exec(link);
  return match ? match[1] : null;
}
