import { splitLink } from "./runLabels";

/** Text from research, with its web address (if it has one) as a link. */
export function LinkedText({ text, className }: { text: string; className?: string }) {
  const { before, url, after } = splitLink(text);
  if (!url) return <span className={className}>{text}</span>;
  return (
    <span className={className}>
      {before}
      <a href={url} target="_blank" rel="noreferrer noopener" className="text-accent hover:underline" onClick={(event) => event.stopPropagation()}>
        {before.trim() ? "link" : url.replace(/^https?:\/\/(www\.)?/, "")}
      </a>
      {after}
    </span>
  );
}
