import type { RefObject } from "react";

// The normal offline bundle has no renderer, extra controls or Three.js dependency.
export const living = false;
export function Living(_props: {
  target: RefObject<HTMLButtonElement | null>;
  demo: boolean;
  quiet: boolean;
  event: string;
}) { return null; }
