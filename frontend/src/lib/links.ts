/**
 * Only plain web addresses become links (review S15). The backend checks too; this is the
 * last line, since React doesn't block `javascript:` URLs in href.
 */
export function safeHref(url: string): string | undefined {
  try {
    const parsed = new URL(url);
    return parsed.protocol === "https:" || parsed.protocol === "http:" ? parsed.href : undefined;
  } catch {
    return undefined;
  }
}
