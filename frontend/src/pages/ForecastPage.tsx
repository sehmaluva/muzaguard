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
  const reportIds = gated?.contributing_report_ids ?? [];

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
          <span className="eoc-eyebrow">RATE OF RISE</span>
          <h1 className="eoc-page-title">River decision</h1>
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
              <span>{isQueueing ? "Evaluating…" : "Queue Early Warning"}</span>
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
            Go to Warnings Queue
          </button>
        </div>
      ) : null}

      <div className="eoc-panel" style={{ marginBottom: "22px" }}>
        <div className="eoc-panel-header">
          <div>
            <span className="panel-kicker">OPERATIONAL RULE</span>
            <h3>Rate of rise, with reporter support beside it</h3>
          </div>
          {gated ? <StatusBadge type="risk" value={gated.risk_level} /> : null}
        </div>

        <div className="eoc-panel-body">
          <p className="threat-explanation">
            {gated?.explanation || "Two water-level readings inside the rate window are required."}
          </p>
          <p className="text-muted">
            Sensor level before reports: {gated?.sensor_risk_level || "—"}.
            {" "}
            Rate: {gated?.rate_cm_per_min != null ? `${gated.rate_cm_per_min.toFixed(3)} cm/min` : "—"}.
            {" "}
            Window: {gated?.window_minutes != null ? `${gated.window_minutes} min` : "—"}.
          </p>
          <p className="text-muted">
            Reporter support is separate from this sensor level.
            {gated?.corroboration_applied
              ? " Historical rule: this saved decision raised the level by one step. That rule is no longer used."
              : " This decision does not adjust the sensor risk for community reports."}
            {reportIds.length ? ` Report ids: ${reportIds.join(", ")}.` : ""}
          </p>
          {gated?.corroboration_reason ? <p>{gated.corroboration_reason}</p> : null}
        </div>
      </div>

      <div className="eoc-panel">
        <div className="eoc-panel-header">
          <div>
            <span className="panel-kicker">COMPARISON ONLY</span>
            <h3>Notes that do not send a warning</h3>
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
                  This is the level used to queue a warning. Moderate and high queue a pending SMS. A coordinator approves it before anything is sent.
                </td>
              </tr>
              <tr>
                <td><strong>Sensor threshold, before reports</strong></td>
                <td><StatusBadge type="risk" value={review?.threshold_baseline.risk_level} size="sm" /></td>
                <td>{review?.threshold_baseline.explanation || "Needs two readings in the time window."}</td>
              </tr>
              <tr>
                <td><strong>Persistence comparison</strong></td>
                <td><StatusBadge type="risk" value={review?.persistence_baseline.risk_level} size="sm" /></td>
                <td>{review?.persistence_baseline.explanation || "Carries the latest water level forward."}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
};
