import type { ReactNode } from "react";
import { StrictMode } from "react";

/** Single place for app-wide providers. Router is provided in App; no global store needed yet. */
export function AppProviders({ children }: { children: ReactNode }) {
  return <StrictMode>{children}</StrictMode>;
}
