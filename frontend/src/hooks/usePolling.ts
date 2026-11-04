import { useEffect, useRef } from "react";

/** How often an in-use dashboard asks the API for new alerts and IKS reports. */
export const POLL_INTERVAL_MS = 60_000;

/** Stop polling after this long with no mouse, keyboard, touch, or tab focus. */
export const POLL_IDLE_MS = 10 * 60 * 1000;

const ACTIVITY_EVENTS = ["mousemove", "mousedown", "keydown", "wheel", "touchstart", "touchmove"] as const;

/**
 * Call `callback` on a timer while the tab is visible and someone has used it
 * recently. The timer stops while the tab is hidden, and after about 10
 * minutes with no mouse, keyboard, or touch input. The next activity, or
 * showing the tab again, runs one refresh immediately and restarts the timer.
 */
export function usePolling(callback: () => void, intervalMs = POLL_INTERVAL_MS, enabled = true) {
  const saved = useRef(callback);
  saved.current = callback;

  useEffect(() => {
    if (!enabled) return;

    let timer = 0;
    let idleTimer = 0;
    let idle = false;

    const stopInterval = () => {
      window.clearInterval(timer);
      timer = 0;
    };

    const startInterval = () => {
      stopInterval();
      if (idle || document.visibilityState === "hidden") return;
      timer = window.setInterval(() => {
        if (idle || document.visibilityState === "hidden") return;
        saved.current();
      }, intervalMs);
    };

    const armIdle = () => {
      window.clearTimeout(idleTimer);
      idleTimer = window.setTimeout(() => {
        idle = true;
        stopInterval();
      }, POLL_IDLE_MS);
    };

    const wake = () => {
      const wasIdle = idle;
      idle = false;
      armIdle();
      if (document.visibilityState === "hidden") {
        stopInterval();
        return;
      }
      // Refresh immediately only when polling was stopped. Activity while a
      // timer is already running just keeps the idle window open.
      if (wasIdle || timer === 0) {
        saved.current();
        startInterval();
      }
    };

    const onVisibility = () => {
      if (document.visibilityState === "hidden") {
        stopInterval();
        return;
      }
      wake();
    };

    const onActivity = () => {
      if (idle || timer === 0 || document.visibilityState === "hidden") {
        wake();
        return;
      }
      armIdle();
    };

    armIdle();
    if (document.visibilityState !== "hidden") {
      startInterval();
    }

    document.addEventListener("visibilitychange", onVisibility);
    for (const eventName of ACTIVITY_EVENTS) {
      window.addEventListener(eventName, onActivity, { passive: true });
    }

    return () => {
      stopInterval();
      window.clearTimeout(idleTimer);
      document.removeEventListener("visibilitychange", onVisibility);
      for (const eventName of ACTIVITY_EVENTS) {
        window.removeEventListener(eventName, onActivity);
      }
    };
  }, [enabled, intervalMs]);
}
