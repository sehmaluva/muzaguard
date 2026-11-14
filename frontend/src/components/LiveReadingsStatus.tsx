import { formatHarareClock } from "../time/harare";

export function LiveReadingsStatus({
  paused,
  updatedAt,
  pollMs,
  socketConnected = false,
}: {
  paused: boolean;
  updatedAt: Date | null;
  pollMs?: number;
  socketConnected?: boolean;
}) {
  const stamp = updatedAt ? `${formatHarareClock(updatedAt)} CAT` : "waiting";
  const every = !socketConnected && pollMs ? ` every ${Math.round(pollMs / 1000)}s` : "";
  const label = paused ? "Paused" : socketConnected ? "Live" : `Polling${every}`;
  return (
    <p className="live-readings-status" role="status">
      <span className={`live-dot${paused ? " is-paused" : ""}`} aria-hidden="true" />
      {label} · {stamp}
    </p>
  );
}
