import { useCallback, useEffect, useRef, useState } from "react";
import { api, readingsWebSocketUrl } from "../services/api";
import { Reading } from "../types";

/** How often a visible graph asks for readings while the socket is down. */
export const LIVE_READING_POLL_MS = 2_000;

const RECONNECT_MAX_MS = 15_000;

export interface LiveReadingsQuery {
  pageSize?: number;
  pollMs?: number;
  /** Milliseconds before the newest sample. Null keeps the stored history. */
  rangeMs?: number | null;
  maxPoints?: number;
}

export function upsertReading(current: Reading[], incoming: Reading): Reading[] {
  const next = current.filter((item) => item.id !== incoming.id);
  next.push(incoming);
  next.sort((a, b) => {
    const delta = Date.parse(a.recorded_at) - Date.parse(b.recorded_at);
    if (delta !== 0 && Number.isFinite(delta)) return delta;
    return a.id - b.id;
  });
  return next;
}

export function withinRange(readings: Reading[], rangeMs: number | null): Reading[] {
  if (rangeMs == null || readings.length === 0) return readings;
  const latest = readings.reduce((max, reading) => {
    const stamp = Date.parse(reading.recorded_at);
    return Number.isFinite(stamp) ? Math.max(max, stamp) : max;
  }, 0);
  if (!latest) return readings;
  const cutoff = latest - rangeMs;
  return readings.filter((reading) => {
    const stamp = Date.parse(reading.recorded_at);
    return Number.isFinite(stamp) && stamp >= cutoff;
  });
}

/**
 * Keep one station's history fresh while the tab is open.
 * A socket push updates the series immediately. Polling runs only when the
 * socket is down, and a hidden tab does not poll.
 */
export function useLiveDeviceReadings(
  token: string,
  deviceId: string,
  pageSizeOrQuery: number | LiveReadingsQuery = 600,
  pollMsArg = LIVE_READING_POLL_MS,
) {
  const query: LiveReadingsQuery =
    typeof pageSizeOrQuery === "number"
      ? { pageSize: pageSizeOrQuery, pollMs: pollMsArg }
      : pageSizeOrQuery;
  const pageSize = query.pageSize ?? 600;
  const pollMs = query.pollMs ?? pollMsArg;
  const rangeMs = query.rangeMs ?? null;
  const maxPoints = query.maxPoints;

  const [readings, setReadings] = useState<Reading[]>([]);
  const [updatedAt, setUpdatedAt] = useState<Date | null>(null);
  const [paused, setPaused] = useState(false);
  const [error, setError] = useState("");
  const [socketConnected, setSocketConnected] = useState(false);
  const inFlight = useRef(false);
  const again = useRef(false);
  const generation = useRef(0);
  const deviceRef = useRef(deviceId);
  deviceRef.current = deviceId;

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
      const since =
        rangeMs == null ? undefined : new Date(Date.now() - rangeMs).toISOString();
      const page = await api.readingsHistory(token, deviceId, pageSize, since, maxPoints);
      if (gen !== generation.current) return;
      const fetched = [...(page.results || [])].reverse();
      setReadings((current) => {
        const ids = new Set(fetched.map((item) => item.id));
        const extras = current.filter((item) => item.device_id === deviceId && !ids.has(item.id));
        return withinRange(extras.reduce(upsertReading, fetched), rangeMs);
      });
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
  }, [token, deviceId, pageSize, rangeMs, maxPoints]);

  useEffect(() => {
    generation.current += 1;
    setReadings([]);
    setError("");
    void load();
  }, [load]);

  useEffect(() => {
    if (!token || !deviceId) return;
    let socket: WebSocket | null = null;
    let reconnectTimer = 0;
    let closed = false;
    let delay = 1000;
    const gen = generation.current;

    const connect = () => {
      if (closed) return;
      let ws: WebSocket;
      try {
        ws = new WebSocket(readingsWebSocketUrl(token));
      } catch {
        setSocketConnected(false);
        reconnectTimer = window.setTimeout(connect, delay);
        delay = Math.min(delay * 2, RECONNECT_MAX_MS);
        return;
      }
      socket = ws;
      ws.onopen = () => {
        if (closed) {
          ws.close();
          return;
        }
        delay = 1000;
        setSocketConnected(true);
        setError("");
        void load();
      };
      ws.onmessage = (event) => {
        if (gen !== generation.current) return;
        let body: { type?: string; reading?: Reading } | null = null;
        try {
          body = JSON.parse(String(event.data));
        } catch {
          return;
        }
        const reading = body?.reading;
        if (body?.type !== "reading" || !reading || reading.device_id !== deviceRef.current) return;
        setReadings((current) => withinRange(upsertReading(current, reading), rangeMs));
        setUpdatedAt(new Date());
        setError("");
      };
      ws.onerror = () => {
        ws.close();
      };
      ws.onclose = () => {
        setSocketConnected(false);
        if (closed) return;
        reconnectTimer = window.setTimeout(connect, delay);
        delay = Math.min(delay * 2, RECONNECT_MAX_MS);
      };
    };

    connect();
    return () => {
      closed = true;
      window.clearTimeout(reconnectTimer);
      setSocketConnected(false);
      socket?.close();
    };
  }, [token, deviceId, load, rangeMs]);

  useEffect(() => {
    if (socketConnected) return;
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
  }, [load, pollMs, socketConnected]);

  return { readings, updatedAt, paused, error, pollMs, socketConnected, refresh: load };
}
