import { useState } from "react";

import { AlertRecord, Reading, ReviewPacket } from "../services/api";

interface ReviewPageProps {
  deviceId: string;
  review: ReviewPacket | null;
  readings: Reading[];
  alerts: AlertRecord[];
  canDecide: boolean;
  onQueue: () => Promise<string>;
  onDecide: (alertId: number, action: "approve" | "reject", reason: string) => Promise<void>;
}

const FEATURE_LABELS: Record<string, string> = {
  water_level_cm: "Water level",
  rainfall_mm: "Rainfall",
  rate_cm_per_min: "Rate of rise",
  soil_moisture_pct: "Soil moisture",
};

function featureLabel(feature: string) {
  return FEATURE_LABELS[feature] ?? feature.replace(/_/g, " ");
}

function readable(text: string) {
  return text
    .replace(/water_level_cm/g, "water level")
    .replace(/rate_cm_per_min/g, "rate of rise")
    .replace(/rainfall_mm/g, "rainfall")
    .replace(/soil_moisture_pct/g, "soil moisture");
}

function statusLabel(status: string) {
  if (status === "ml_prediction") return "Model used";
  if (status === "fallback") return "Fallback rule";
  if (status === "unknown") return "Unknown";
  return status.replace(/_/g, " ");
}

function levelClass(level: string | null) {
  return level ? `chip chip-${level}` : "chip";
}

function Spark({ values }: { values: number[] }) {
  if (values.length < 2) return null;
  const min = Math.min(...values);
  const max = Math.max(...values);
  const span = max - min || 1;
  const width = 128;
  const height = 36;
  const path = values
    .map((value, index) => {
      const x = (index / (values.length - 1)) * width;
      const y = height - ((value - min) / span) * (height - 6) - 3;
      return `${index === 0 ? "M" : "L"}${x.toFixed(1)} ${y.toFixed(1)}`;
    })
    .join(" ");
  return (
    <svg className="spark" viewBox={`0 0 ${width} ${height}`} aria-hidden="true">
      <path d={path} />
    </svg>
  );
}

function AlertDecision({
  alert,
  canDecide,
  onDecide,
}: {
  alert: AlertRecord;
  canDecide: boolean;
  onDecide: (alertId: number, action: "approve" | "reject", reason: string) => Promise<void>;
}) {
  const [reason, setReason] = useState("");
  return (
    <form
      className="alert-card"
      onSubmit={(event) => {
        event.preventDefault();
        void onDecide(alert.id, "approve", reason);
      }}
    >
      <div className="alert-meta">
        <span className={levelClass(alert.risk_level)}>{alert.risk_level}</span>
        {alert.recipient_phone ? <span className="mono">{alert.recipient_phone}</span> : null}
      </div>
      <p className="message-sn">{alert.message_shona}</p>
      <p className="message-en">{alert.message_english}</p>
      {canDecide ? (
        <>
          <label>
            Why are you approving or rejecting this?
            <input value={reason} onChange={(event) => setReason(event.target.value)} required />
          </label>
          <div className="row">
            <button className="btn" type="submit">
              Approve and send
            </button>
            <button
              className="btn danger"
              type="button"
              onClick={() => {
                if (!reason.trim()) return;
                void onDecide(alert.id, "reject", reason);
              }}
            >
              Reject
            </button>
          </div>
        </>
      ) : null}
    </form>
  );
}

function Metric({
  label,
  value,
  unit,
  series,
}: {
  label: string;
  value: number | null | undefined;
  unit: string;
  series?: number[];
}) {
  return (
    <article className="metric">
      <p className="eyebrow">{label}</p>
      <p className="metric-value">
        {value ?? "—"}
        <span>{unit}</span>
      </p>
      {series ? <Spark values={series} /> : null}
    </article>
  );
}

export default function ReviewPage({
  deviceId,
  review,
  readings,
  alerts,
  canDecide,
  onQueue,
  onDecide,
}: ReviewPageProps) {
  const [notice, setNotice] = useState("");
  const pending = alerts.filter((alert) => alert.status === "pending");
  const latest = readings.find((reading) => reading.device_id === deviceId) ?? readings[0];
  const levels = (review?.readings ?? [])
    .map((reading) => reading.water_level_cm)
    .filter((value): value is number => value != null);

  async function queue() {
    setNotice(await onQueue());
  }

  async function decide(alertId: number, action: "approve" | "reject", reason: string) {
    await onDecide(alertId, action, reason);
    setNotice(action === "approve" ? "Warning sent in Shona and English." : "Warning rejected.");
  }

  const model = review?.lightgbm ?? null;
  const maxShap = model
    ? Math.max(...model.explanations.map((item) => Math.abs(item.shap)), 0.01)
    : 1;

  return (
    <div className="review">
      <section className="situation">
        <div>
          <p className="eyebrow">Gauge</p>
          <h2>{deviceId}</h2>
          {!latest ? <p className="quiet">No reading has arrived for this device yet.</p> : null}
        </div>
        {canDecide ? (
          <button className="btn" type="button" onClick={queue}>
            Queue warning
          </button>
        ) : null}
      </section>

      <div className="metrics">
        <Metric label="Water" value={latest?.water_level_cm} unit="cm" series={levels} />
        <Metric label="Rain" value={latest?.rainfall_mm} unit="mm" />
        <Metric label="Soil" value={latest?.soil_moisture_pct} unit="%" />
      </div>

      {notice ? (
        <p className="notice" role="status">
          {notice}
        </p>
      ) : null}

      {review ? (
        <>
          <p className={`callout callout-${review.iks_corroboration.priority}`}>
            <span className="callout-label">IKS {review.iks_corroboration.priority}</span>
            <span>
              {review.iks_corroboration.reason}
              {review.iks_corroboration.indicators.length
                ? ` Signs: ${review.iks_corroboration.indicators.join(", ")}.`
                : ""}
            </span>
          </p>

          <div className="assess">
            <article className="panel model-card">
              <header className="panel-head">
                <div>
                  <p className="eyebrow">Model</p>
                  <h3>LightGBM + SHAP</h3>
                </div>
                {model ? (
                  <div className="model-score">
                    <strong>{(model.probability * 100).toFixed(0)}%</strong>
                    <span className={levelClass(model.risk_level)}>{model.risk_level}</span>
                  </div>
                ) : null}
              </header>
              {model ? (
                <>
                  <p>{readable(model.explanation)}</p>
                  <div className="shap">
                    {model.explanations.map((item) => (
                      <div className="shap-row" key={item.feature}>
                        <span>{featureLabel(item.feature)}</span>
                        <div className="shap-track">
                          <i
                            className={item.shap >= 0 ? "pos" : "neg"}
                            style={{ width: `${(Math.abs(item.shap) / maxShap) * 100}%` }}
                          />
                        </div>
                        <span className="mono">
                          {item.shap > 0 ? "+" : ""}
                          {item.shap.toFixed(2)}
                        </span>
                      </div>
                    ))}
                  </div>
                  <p className="legend">
                    <i className="swatch pos" /> raises risk
                    <i className="swatch neg" /> lowers risk
                  </p>
                </>
              ) : (
                <p>Not enough water-level data for the model.</p>
              )}
            </article>

            <div className="side-stack">
              <article className="panel">
                <p className="eyebrow">Baseline</p>
                <h3>Threshold rule</h3>
                <p>
                  <span className={levelClass(review.threshold_baseline.risk_level)}>
                    {review.threshold_baseline.risk_level ?? "unavailable"}
                  </span>
                </p>
                <p className="quiet">{review.threshold_baseline.explanation}</p>
              </article>
              <article className="panel">
                <p className="eyebrow">Baseline</p>
                <h3>Persistence</h3>
                <p>
                  <span className={levelClass(review.persistence_baseline.risk_level)}>
                    {review.persistence_baseline.risk_level ?? "unavailable"}
                  </span>
                </p>
                <p className="quiet">{review.persistence_baseline.explanation}</p>
              </article>
            </div>
          </div>

          <article className="decision">
            <div>
              <p className="eyebrow">Shown to the reviewer</p>
              <h3>Gated decision</h3>
              <p className="quiet">{review.gated_decision.explanation}</p>
            </div>
            <div className="model-score">
              <strong>{statusLabel(review.gated_decision.status)}</strong>
              <span className={levelClass(review.gated_decision.risk_level)}>
                {review.gated_decision.risk_level ?? "unknown"}
              </span>
            </div>
          </article>
        </>
      ) : null}

      <section className="queue">
        <header className="panel-head">
          <div>
            <p className="eyebrow">SMS</p>
            <h3>Waiting for a person</h3>
          </div>
        </header>
        {pending.length === 0 ? (
          <p className="empty">Nothing is waiting for approval.</p>
        ) : (
          pending.map((alert) => (
            <AlertDecision key={alert.id} alert={alert} canDecide={canDecide} onDecide={decide} />
          ))
        )}
      </section>
    </div>
  );
}
