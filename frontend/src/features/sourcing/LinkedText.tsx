import { shortUrl } from "./evidence";
import { linkParts } from "./runLabels";

/** How a link reads anywhere in research: underlined, so nobody has to hover to find out what clicks. */
export const LINK = "text-accent underline decoration-accent/40 underline-offset-2 hover:decoration-accent";

/** Text from research or a reviewer, with every web address in it as a link. A click opens it in a new tab and leaves the row as it is. */
export function LinkedText({ text, className }: { text: string; className?: string }) {
  const parts = linkParts(text).map((part, index) =>
    part.url ? (
      <a key={index} href={part.url} target="_blank" rel="noreferrer noopener" className={`break-words ${LINK}`} onClick={(event) => event.stopPropagation()}>
        {shortUrl(part.text)}
      </a>
    ) : (
      part.text
    ),
  );
  return className ? <span className={className}>{parts}</span> : <>{parts}</>;
}
