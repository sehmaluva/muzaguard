import { formatHarareClock } from "../time/harare";

export function LiveReadingsStatus({
  paused,
  updatedAt,
  pollMs,
}: {
  paused: boolean;
  updatedAt: Date | null;
  pollMs?: number;
}) {
  const stamp = updatedAt ? `${formatHarareClock(updatedAt)} CAT` : "waiting";
  const every = pollMs ? ` every ${Math.round(pollMs / 1000)}s` : "";
  return (
    <p className="live-readings-status" role="status">
      <span className={`live-dot${paused ? " is-paused" : ""}`} aria-hidden="true" />
      {paused ? "Paused" : `Live${every}`} · {stamp}
    </p>
  );
}
