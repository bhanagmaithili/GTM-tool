import type { AnchorHTMLAttributes, ReactNode } from "react";
import { isExternalHref, safeHref } from "../lib/safeHref";

type SafeLinkProps = Omit<AnchorHTMLAttributes<HTMLAnchorElement>, "href" | "target" | "rel"> & {
  href: string | null | undefined;
  children: ReactNode;
};

/**
 * Link for URLs that come from stored or vendor data (LinkedIn, websites,
 * Drive/recording links, research sources). A value that safeHref rejects
 * (javascript:, data:, …) renders as plain text with the same class/style, so
 * it can never run script in the CRM's origin. Web links open in a new tab.
 */
export default function SafeLink({ href, children, className, style, title, ...rest }: SafeLinkProps) {
  const safe = safeHref(href);
  if (!safe) {
    return (
      <span className={className} style={style} title={title}>
        {children}
      </span>
    );
  }
  const external = isExternalHref(safe);
  return (
    <a
      {...rest}
      className={className}
      style={style}
      title={title}
      href={safe}
      target={external ? "_blank" : undefined}
      rel={external ? "noopener noreferrer" : undefined}
    >
      {children}
    </a>
  );
}
