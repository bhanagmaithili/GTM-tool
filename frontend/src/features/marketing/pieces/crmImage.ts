import { Image } from "@tiptap/extension-image";

export const CRM_FILE = /^crm-file:([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})$/i;
/** Turns an image address from the text into something a browser can show: a blob URL for a piece's own file (fetched with the person's session, never a public address), the address itself for https, null for anything else or a file that is not there. */
export type ResolveImage = (src: string) => Promise<string | null>;
export const isImageSrc = (src: string) => CRM_FILE.test(src) || /^https:\/\/\S+$/i.test(src);

const missing = (alt: string) => {
  const box = document.createElement("span");
  box.className = "inline-block rounded border border-dashed border-line px-2 py-1 text-sm text-fg-muted";
  box.textContent = `Image not found${alt ? `: ${alt}` : ""}`;
  return box;
};

/** The editor's Image node, drawn from the resolver: a crm-file image shows from its blob, an https image from its address, anything else (or a failure) as a plain "Image not found" box. The stored text keeps the original address. */
export const imageWithResolver = (resolve: ResolveImage) => Image.extend({
  addNodeView() {
    return ({ node }) => {
      const src = String(node.attrs.src ?? ""), alt = String(node.attrs.alt ?? "");
      const wrap = document.createElement("span");
      wrap.className = "inline-block max-w-full";
      const img = document.createElement("img");
      img.alt = alt;
      img.className = "h-auto max-w-full rounded";
      wrap.appendChild(img);
      const failed = () => wrap.replaceChildren(missing(alt));
      if (!isImageSrc(src)) failed();
      else void resolve(src).then((url) => (url ? (img.src = url) : failed()), failed);
      img.onerror = failed;
      return { dom: wrap, update: (next) => next.type === node.type && String(next.attrs.src ?? "") === src && String(next.attrs.alt ?? "") === alt };
    };
  },
});
