import { useEffect, useState } from "react";
import { formatHarareClock } from "../time/harare";

export function HarareClock() {
  const [now, setNow] = useState(() => new Date());

  useEffect(() => {
    const timer = window.setInterval(() => setNow(new Date()), 1000);
    return () => window.clearInterval(timer);
  }, []);

  const time = formatHarareClock(now);
  return (
    <time className="harare-clock" dateTime={now.toISOString()} aria-label={`Zimbabwe time ${time} CAT`}>
      <span className="harare-clock-time">{time}</span>
      <span className="harare-clock-zone">CAT</span>
    </time>
  );
}
