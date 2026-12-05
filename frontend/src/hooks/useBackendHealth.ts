import { useCallback, useEffect, useRef, useState } from "react";
import { getHealth } from "../lib/api";
import type { HealthResponse } from "../types/api";

export type BackendConnection = "checking" | "connected" | "disconnected";

const REFRESH_INTERVAL_MS = 60_000;

export function useBackendHealth(refreshMs: number = REFRESH_INTERVAL_MS) {
  const [connection, setConnection] = useState<BackendConnection>("checking");
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const controllerRef = useRef<AbortController | null>(null);

  const check = useCallback(async (showChecking: boolean) => {
    controllerRef.current?.abort();
    const controller = new AbortController();
    controllerRef.current = controller;
    if (showChecking) setConnection("checking");
    try {
      const result = await getHealth(controller.signal);
      if (controller.signal.aborted) return;
      setHealth(result);
      setConnection("connected");
    } catch {
      if (controller.signal.aborted) return;
      setHealth(null);
      setConnection("disconnected");
    }
  }, []);

  useEffect(() => {
    void check(false);
    const timer = setInterval(() => void check(false), refreshMs);
    return () => {
      clearInterval(timer);
      controllerRef.current?.abort();
    };
  }, [check, refreshMs]);

  const retry = useCallback(() => check(true), [check]);
  return { connection, health, retry };
}
