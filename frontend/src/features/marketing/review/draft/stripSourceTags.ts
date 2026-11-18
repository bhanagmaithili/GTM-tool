/** The agent marks each claim with a source tag such as [S:fact:<id>]. The Checker and the source list read them from the stored draft;
 * a reader of the Preview should not see them. This only changes what is drawn, never the stored text. */
const TAG = /[ \t]*\[S:[^\]\n]*\]/g;

export const stripSourceTags = (value: string): string => (value.includes("[S:") ? value.replace(TAG, "").replace(/[ \t]+([.,;:!?])/g, "$1") : value);
