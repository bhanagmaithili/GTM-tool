import { useEffect, useState } from "react";

const read = () => document.documentElement.dataset.beaconExtension ?? null;

/** The Chrome extension marks the CRM's pages when it's installed (and signs itself in from them). */
export function useExtensionVersion(): string | null {
  const [version, setVersion] = useState(read);
  useEffect(() => {
    const observer = new MutationObserver(() => setVersion(read()));
    observer.observe(document.documentElement, { attributes: true, attributeFilter: ["data-beacon-extension"] });
    return () => observer.disconnect();
  }, []);
  return version;
}
