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
      <p>
        To {alert.recipient_phone} · {alert.risk_level}
      </p>
      <p className="shona">{alert.message_shona}</p>
      <p>{alert.message_english}</p>
      {canDecide ? (
        <>
          <label>
            Why are you approving or rejecting this?
            <input value={reason} onChange={(event) => setReason(event.target.value)} required />
          </label>
          <div className="row">
            <button type="submit">Approve and send</button>
            <button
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

function levelClass(level: string | null) {
  return level ? `level level-${level}` : "level";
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

  async function queue() {
    setNotice(await onQueue());
  }

  async function decide(alertId: number, action: "approve" | "reject", reason: string) {
    await onDecide(alertId, action, reason);
    setNotice(action === "approve" ? "Warning sent in Shona and English." : "Warning rejected.");
  }

  return (
    <div className="review">
      <section className="summary">
        <div>
          <p className="eyebrow">Latest gauge</p>
          <h2>{deviceId}</h2>
          {latest ? (
            <p>
              Water {latest.water_level_cm ?? "—"} cm · rain {latest.rainfall_mm ?? "—"} mm · soil{" "}
              {latest.soil_moisture_pct ?? "—"}%
            </p>
          ) : (
            <p>No reading has arrived for this device yet.</p>
          )}
        </div>
        {canDecide ? (
          <button type="button" onClick={queue}>
            Queue warning
          </button>
        ) : null}
      </section>
      {notice ? <p className="notice">{notice}</p> : null}
      {review ? (
        <>
          <p className={`banner banner-${review.iks_corroboration.priority}`}>
            IKS {review.iks_corroboration.priority}: {review.iks_corroboration.reason}
            {review.iks_corroboration.indicators.length
              ? ` Signs: ${review.iks_corroboration.indicators.join(", ")}.`
              : ""}
          </p>
          <div className="cards">
            <article>
              <h3>LightGBM + SHAP</h3>
              {review.lightgbm ? (
                <>
                  <p className={levelClass(review.lightgbm.risk_level)}>
                    {review.lightgbm.risk_level} · {(review.lightgbm.probability * 100).toFixed(0)}%
                  </p>
                  <p>{review.lightgbm.explanation}</p>
                  <ul>
                    {review.lightgbm.explanations.map((item) => (
                      <li key={item.feature}>
                        {item.feature}: {item.shap > 0 ? "+" : ""}
                        {item.shap.toFixed(2)}
                      </li>
                    ))}
                  </ul>
                </>
              ) : (
                <p>Not enough water-level data for the model.</p>
              )}
            </article>
            <article>
              <h3>Threshold rule</h3>
              <p className={levelClass(review.threshold_baseline.risk_level)}>
                {review.threshold_baseline.risk_level ?? "unavailable"}
              </p>
              <p>{review.threshold_baseline.explanation}</p>
            </article>
            <article>
              <h3>Persistence</h3>
              <p className={levelClass(review.persistence_baseline.risk_level)}>
                {review.persistence_baseline.risk_level ?? "unavailable"}
              </p>
              <p>{review.persistence_baseline.explanation}</p>
            </article>
          </div>
          <article className="gated">
            <h3>Decision shown to the reviewer</h3>
            <p className={levelClass(review.gated_decision.risk_level)}>
              {review.gated_decision.status} · {review.gated_decision.risk_level ?? "unknown"}
            </p>
            <p>{review.gated_decision.explanation}</p>
          </article>
        </>
      ) : null}
      <section>
        <h3>Queued warnings</h3>
        {pending.length === 0 ? <p>Nothing is waiting for approval.</p> : null}
        {pending.map((alert) => (
          <AlertDecision
            key={alert.id}
            alert={alert}
            canDecide={canDecide}
            onDecide={decide}
          />
        ))}
      </section>
    </div>
  );
}
