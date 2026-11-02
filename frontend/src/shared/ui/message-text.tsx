/** A message as it'll read: its [words](url) as a link on the words, and its **words** in bold. Only web addresses become links. */
export function MessageText({ text }: { text: string }) {
  const parts = text.split(/(\[[^\]\n]+\]\(https?:\/\/[^\s)]+\)|\*\*[^*\n]+\*\*)/);
  return (
    <>
      {parts.map((part, index) => {
        const link = /^\[([^\]\n]+)\]\((https?:\/\/[^\s)]+)\)$/.exec(part);
        if (link) {
          return (
            <a key={index} href={link[2]} target="_blank" rel="noreferrer" className="text-accent hover:underline">
              {link[1]}
            </a>
          );
        }
        const bold = /^\*\*([^*\n]+)\*\*$/.exec(part);
        return bold ? <strong key={index}>{bold[1]}</strong> : part;
      })}
    </>
  );
}
