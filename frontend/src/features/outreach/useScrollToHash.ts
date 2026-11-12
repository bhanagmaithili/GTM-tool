import { useEffect } from "react";
import { useLocation } from "react-router-dom";

/** A link to a section of this page (a My day reminder's, say) lands on it once the page has something to show. */
export function useScrollToHash(ready: boolean) {
  const { hash } = useLocation();
  useEffect(() => {
    if (ready && hash.length > 1) document.getElementById(decodeURIComponent(hash.slice(1)))?.scrollIntoView?.({ block: "start" });
  }, [ready, hash]);
}
