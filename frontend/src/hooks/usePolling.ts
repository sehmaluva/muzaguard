import { useEffect, useRef } from "react";

/**
 * Call `callback` on a timer. The timer is cleared while the browser tab is
 * hidden, and one refresh runs as soon as the tab is visible again.
 */
export function usePolling(callback: () => void, intervalMs = 15000, enabled = true) {
  const saved = useRef(callback);
  saved.current = callback;

  useEffect(() => {
    if (!enabled) return;

    let timer = 0;
    const tick = () => {
      if (document.visibilityState === "hidden") return;
      saved.current();
    };
    const start = () => {
      window.clearInterval(timer);
      timer = window.setInterval(tick, intervalMs);
    };
    const onVisibility = () => {
      if (document.visibilityState === "hidden") {
        window.clearInterval(timer);
        timer = 0;
        return;
      }
      tick();
      start();
    };

    start();
    document.addEventListener("visibilitychange", onVisibility);
    return () => {
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, [enabled, intervalMs]);
}
