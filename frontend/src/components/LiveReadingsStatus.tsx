import { formatHarareClock } from "../time/harare";

export function LiveReadingsStatus({ paused, updatedAt }: { paused: boolean; updatedAt: Date | null }) {
  const stamp = updatedAt ? `${formatHarareClock(updatedAt)} CAT` : "waiting";
  return (
    <p className="live-readings-status" role="status">
      <span className={`live-dot${paused ? " is-paused" : ""}`} aria-hidden="true" />
      {paused ? "Paused" : "Live"} · {stamp}
    </p>
  );
}
