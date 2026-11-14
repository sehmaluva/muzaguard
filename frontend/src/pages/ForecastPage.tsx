import { useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  RefreshCw,
} from "lucide-react";
import { StatusBadge } from "../components/StatusBadge";
import { ReviewPacket } from "../types";

interface ForecastPageProps {
  deviceId: string;
  onDeviceChange: (id: string) => void;
  review: ReviewPacket | null;
  canDecide: boolean;
  onRefresh: () => Promise<void>;
  onQueueAlert: () => Promise<string>;
  onNavigateToAlerts: () => void;
}

export const ForecastPage: React.FC<ForecastPageProps> = ({
  deviceId,
  onDeviceChange,
  review,
  canDecide,
  onRefresh,
  onQueueAlert,
  onNavigateToAlerts,
}) => {
  const [isRefreshing, setIsRefreshing] = useState(false);
  const [isQueueing, setIsQueueing] = useState(false);
  const [actionNotice, setActionNotice] = useState<string | null>(null);

  const gated = review?.gated_decision ?? null;
  const rule = review?.three_check ?? null;
  const checks = [
    ["Check 1 · Water level", "2 readings at or above watch (20 cm / 10 cm gap) or danger (25 cm / 5 cm gap).", rule?.checks.water_level],
    ["Check 2 · Rising trend", "2 rising steps across 3 readings. A single spike is ignored.", rule?.checks.rising_trend],
    ["Check 3 · Trusted IKS", "A recent flood-sign report from an approved IKS provider, village head, or ward coordinator.", rule?.checks.trusted_iks],
  ] as const;

  const handleQueue = async () => {
    if (!canDecide) return;
    setIsQueueing(true);
    setActionNotice(null);
    try {
      const msg = await onQueueAlert();
      setActionNotice(msg);
    } catch (err) {
      setActionNotice(err instanceof Error ? err.message : "Failed to queue alert.");
    } finally {
      setIsQueueing(false);
    }
  };

  return (
    <div className="eoc-page">
      <header className="eoc-page-header">
        <div>
          <span className="eoc-eyebrow">THREE-CHECK RULE</span>
          <h1 className="eoc-page-title">Risk decision</h1>
        </div>

        <div className="eoc-header-controls">
          <div className="station-selector-wrap">
            <label htmlFor="forecast-station">Node:</label>
            <input
              id="forecast-station"
              type="text"
              value={deviceId}
              onChange={(e) => onDeviceChange(e.target.value)}
              className="eoc-input station-input"
            />
          </div>

          <button
            type="button"
            className="btn btn-secondary"
            onClick={async () => {
              setIsRefreshing(true);
              try {
                await onRefresh();
              } finally {
                setIsRefreshing(false);
              }
            }}
            disabled={isRefreshing}
          >
            <RefreshCw size={14} className={isRefreshing ? "spin" : ""} />
            <span>{isRefreshing ? "Syncing…" : "Refresh"}</span>
          </button>

          {canDecide ? (
            <button
              type="button"
              className="btn btn-primary"
              onClick={handleQueue}
              disabled={isQueueing}
            >
              <AlertTriangle size={15} />
              <span>{isQueueing ? "Evaluating…" : "Queue warning"}</span>
            </button>
          ) : null}
        </div>
      </header>

      {actionNotice ? (
        <div className="eoc-banner banner-info" role="status">
          <CheckCircle2 size={18} />
          <span>{actionNotice}</span>
          <button
            type="button"
            className="btn btn-dark btn-sm"
            onClick={onNavigateToAlerts}
            style={{ marginLeft: "auto" }}
          >
            Open warnings
          </button>
        </div>
      ) : null}

      <div className="eoc-panel" style={{ marginBottom: "22px" }}>
        <div className="eoc-panel-header">
          <div>
            <span className="panel-kicker">ACTIVE RULE</span>
            <h3>Three-check automatic rule</h3>
          </div>
          <span className="badge">{rule?.level ? rule.level : "—"}</span>
        </div>

        <div className="eoc-panel-body">
          <p className="threat-explanation">
            {rule?.summary || "Waiting for station readings."}
          </p>
          <p className="text-muted">
            Flood season is 15 Nov–31 Mar
            {rule ? ` (${rule.flood_season ? "in season, confidence raised" : "outside the season"})` : ""}.
            Confirmed danger is Emergency in any month.
          </p>
          <div className="table-responsive">
            <table className="eoc-table">
              <thead>
                <tr>
                  <th>Check</th>
                  <th>Rule</th>
                  <th>Now</th>
                </tr>
              </thead>
              <tbody>
                {checks.map(([title, text, item]) => (
                  <tr key={title}>
                    <td><strong>{title}</strong></td>
                    <td>{text}</td>
                    <td>{item ? (item.met ? "Met" : "Not met") : "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="text-muted">
            Normal: no public SMS, buzzer off. Watch: buzzer on, no public SMS.
            Warning and Emergency: automatic public SMS and buzzer.
            {rule?.automatic_action ? ` This station: ${rule.automatic_action}` : ""}
          </p>
        </div>
      </div>

      <div className="eoc-panel">
        <div className="eoc-panel-header">
          <div>
            <span className="panel-kicker">BACKGROUND NOTES</span>
            <h3>Rate of rise and thresholds</h3>
          </div>
        </div>

        <div className="table-responsive">
          <table className="eoc-table">
            <thead>
              <tr>
                <th>Note</th>
                <th>Level</th>
                <th>What it means</th>
              </tr>
            </thead>
            <tbody>
              <tr>
                <td><strong>Rate-of-rise rule</strong></td>
                <td><StatusBadge type="risk" value={gated?.risk_level} size="sm" /></td>
                <td>
                  Background only. It does not set the automatic SMS or buzzer level.
                </td>
              </tr>
              <tr>
                <td><strong>Sensor threshold</strong></td>
                <td><StatusBadge type="risk" value={review?.threshold_baseline.risk_level} size="sm" /></td>
                <td>{review?.threshold_baseline.explanation || "Need two readings in the window."}</td>
              </tr>
              <tr>
                <td><strong>Persistence comparison</strong></td>
                <td><StatusBadge type="risk" value={review?.persistence_baseline.risk_level} size="sm" /></td>
                <td>{review?.persistence_baseline.explanation || "Carries last level forward."}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
};
