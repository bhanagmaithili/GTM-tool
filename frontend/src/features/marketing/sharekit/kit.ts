/** Copy text to the clipboard; false when the browser refuses (the caller then says so instead of pretending). */
export async function copyText(text: string): Promise<boolean> {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    return false;
  }
}

export const errorText = (error: unknown, fallback: string) => (error instanceof Error ? error.message : fallback);
