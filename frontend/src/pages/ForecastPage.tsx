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

const FEATURE_LABELS: Record<string, string> = {
  water_level_cm: "River Water Level",
  rainfall_mm: "Cumulative Rainfall",
  rate_cm_per_min: "Rate of Rise",
  soil_moisture_pct: "Soil Moisture Index",
};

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

  const model = review?.lightgbm ?? null;
  const gated = review?.gated_decision ?? null;
  const maxShap = model
    ? Math.max(...model.explanations.map((e) => Math.abs(e.shap)), 0.01)
    : 1;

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
          <span className="eoc-eyebrow">MACHINE LEARNING DECISION SUPPORT</span>
          <h1 className="eoc-page-title">Predictive Forecast & Model Attribution</h1>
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

      {/* Model Assessment Overview Banner */}
      <div className="eoc-panel" style={{ marginBottom: "22px" }}>
        <div className="eoc-panel-header">
          <div>
            <span className="panel-kicker">MODEL CLASSIFICATION</span>
            <h3>LightGBM Early-Warning Prediction</h3>
          </div>
          {model ? <StatusBadge type="risk" value={model.risk_level} /> : null}
        </div>

        <div className="eoc-panel-body">
          <div className="eoc-analytics-grid">
            <div className="model-summary-col">
              <span className="threat-label">OPERATIONAL GATED DECISION</span>
              <div style={{ display: "flex", alignItems: "center", gap: 10, marginBottom: 8 }}>
                <StatusBadge type="risk" value={gated?.risk_level} />
                <span className="threat-confidence">
                  Engine: {gated?.status.replace(/_/g, " ").toUpperCase() || "MONITORING"}
                </span>
              </div>
              <p className="threat-explanation">
                {gated?.explanation || "Model telemetry evaluated against confidence gates."}
              </p>
            </div>

            {model ? (
              <div className="model-kpi-col">
                <span className="model-prob-label">FORECAST PROBABILITY</span>
                <span className="model-prob-value">{(model.probability * 100).toFixed(0)}%</span>
                <span className="model-prob-sub">Confidence score: {gated?.confidence ?? 0.85}</span>
              </div>
            ) : null}
          </div>
        </div>
      </div>

      {/* SHAP Feature Attribution Breakdown */}
      <div className="eoc-panel" style={{ marginBottom: "22px" }}>
        <div className="eoc-panel-header">
          <div>
            <span className="panel-kicker">EXPLAINABLE AI (XAI)</span>
            <h3>SHAP Feature Importance Attribution</h3>
            <p className="text-muted">
              Quantifies how each sensor variable raises or lowers the predicted flood probability relative to the ward baseline.
            </p>
          </div>
        </div>

        <div className="eoc-panel-body">
          {model ? (
            <>
              <p className="shap-summary">{model.explanation}</p>
              <div className="shap-bars-container" style={{ margin: "18px 0" }}>
                {model.explanations.map((item) => {
                  const pct = Math.min(100, (Math.abs(item.shap) / maxShap) * 100);
                  const isPositive = item.shap >= 0;
                  return (
                    <div className="shap-item-row" key={item.feature}>
                      <span className="shap-feat-name">
                        {FEATURE_LABELS[item.feature] || item.feature}
                      </span>
                      <div className="shap-bar-track">
                        <div
                          className={`shap-bar-fill ${isPositive ? "shap-pos" : "shap-neg"}`}
                          style={{ width: `${pct}%` }}
                        />
                      </div>
                      <span className={`shap-val ${isPositive ? "val-pos" : "val-neg"}`}>
                        {isPositive ? "+" : ""}
                        {item.shap.toFixed(2)}
                      </span>
                    </div>
                  );
                })}
              </div>

              <div className="shap-legend">
                <span className="legend-item">
                  <span className="legend-swatch swatch-pos" /> Positive attribution (elevates flood risk probability)
                </span>
                <span className="legend-item">
                  <span className="legend-swatch swatch-neg" /> Negative attribution (reduces flood risk probability)
                </span>
              </div>
            </>
          ) : (
            <p className="text-muted">No model features available for this station yet.</p>
          )}
        </div>
      </div>

      {/* Baseline Consensus Matrix */}
      <div className="eoc-panel">
        <div className="eoc-panel-header">
          <div>
            <span className="panel-kicker">BASELINE CONSENSUS CHECK</span>
            <h3>Model Consensus vs Deterministic Rules</h3>
          </div>
        </div>

        <div className="table-responsive">
          <table className="eoc-table">
            <thead>
              <tr>
                <th>Decision Layer</th>
                <th>Assessed Risk</th>
                <th>Mechanism / Rule Description</th>
              </tr>
            </thead>
            <tbody>
              <tr>
                <td>
                  <strong>LightGBM Gradient Booster</strong>
                </td>
                <td>
                  <StatusBadge type="risk" value={model?.risk_level} size="sm" />
                </td>
                <td>
                  Non-linear multi-variate gradient boosted trees trained on Chadereka basin sensor history.
                </td>
              </tr>
              <tr>
                <td>
                  <strong>Threshold Baseline</strong>
                </td>
                <td>
                  <StatusBadge type="risk" value={review?.threshold_baseline.risk_level} size="sm" />
                </td>
                <td>{review?.threshold_baseline.explanation || "Deterministic threshold boundary."}</td>
              </tr>
              <tr>
                <td>
                  <strong>Persistence Baseline</strong>
                </td>
                <td>
                  <StatusBadge type="risk" value={review?.persistence_baseline.risk_level} size="sm" />
                </td>
                <td>{review?.persistence_baseline.explanation || "Persistence trend extrapolation."}</td>
              </tr>
              <tr>
                <td>
                  <strong>Gated Operational Consensus</strong>
                </td>
                <td>
                  <StatusBadge type="risk" value={gated?.risk_level} size="sm" />
                </td>
                <td>
                  Requires high model confidence or deterministic rate-of-rise threshold fallback before generating SMS warnings.
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
};
