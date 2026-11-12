import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../services/api";
import { Reading } from "../types";

/** How often a visible graph asks for the selected station's readings. */
export const LIVE_READING_POLL_MS = 2_000;

/**
 * Keep one station's history fresh while the tab is open.
 * A fetch still in flight is not started again; a hidden tab does not poll.
 */
export function useLiveDeviceReadings(
  token: string,
  deviceId: string,
  pageSize = 600,
  pollMs = LIVE_READING_POLL_MS,
  /** Optional history window in ms; the server thins it to pageSize points. */
  rangeMs?: number | null,
) {
  const [readings, setReadings] = useState<Reading[]>([]);
  const [updatedAt, setUpdatedAt] = useState<Date | null>(null);
  const [paused, setPaused] = useState(false);
  const [error, setError] = useState("");
  const inFlight = useRef(false);
  const again = useRef(false);
  const generation = useRef(0);

  const load = useCallback(async () => {
    if (!token || !deviceId) return;
    if (typeof document !== "undefined" && document.visibilityState === "hidden") {
      setPaused(true);
      return;
    }
    if (inFlight.current) {
      again.current = true;
      return;
    }
    const gen = generation.current;
    inFlight.current = true;
    try {
      const since = rangeMs ? new Date(Date.now() - rangeMs).toISOString() : undefined;
      const page = rangeMs === undefined
        ? await api.readingsHistory(token, deviceId, pageSize)
        : await api.readingsHistory(token, deviceId, pageSize, since, pageSize);
      if (gen !== generation.current) return;
      setReadings([...(page.results || [])].reverse());
      setUpdatedAt(new Date());
      setError("");
      setPaused(false);
    } catch (err) {
      if (gen !== generation.current) return;
      setError(err instanceof Error ? err.message : "Readings could not be refreshed.");
    } finally {
      inFlight.current = false;
      if (again.current && gen === generation.current) {
        again.current = false;
        void load();
      } else {
        again.current = false;
      }
    }
  }, [token, deviceId, pageSize, rangeMs]);

  useEffect(() => {
    generation.current += 1;
    setReadings([]);
    setError("");
    void load();
  }, [load]);

  useEffect(() => {
    let timer = 0;
    const stop = () => {
      window.clearInterval(timer);
      timer = 0;
    };
    const start = () => {
      stop();
      if (document.visibilityState === "hidden") return;
      timer = window.setInterval(() => {
        void load();
      }, pollMs);
    };
    start();
    const onVisibility = () => {
      if (document.visibilityState === "hidden") {
        stop();
        setPaused(true);
        return;
      }
      setPaused(false);
      void load();
      start();
    };
    document.addEventListener("visibilitychange", onVisibility);
    return () => {
      stop();
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, [load, pollMs]);

  return { readings, updatedAt, paused, error, pollMs, refresh: load };
}
