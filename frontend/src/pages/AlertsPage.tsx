import { useState } from "react";
import {
  AlertCircle,
  CheckCircle2,
  Send,
  XCircle,
} from "lucide-react";
import { StatusBadge } from "../components/StatusBadge";
import { AlertRecord } from "../types";

interface AlertsPageProps {
  alerts: AlertRecord[];
  canDecide: boolean;
  onDecide: (alertId: number, action: "approve" | "reject", reason: string) => Promise<void>;
  onRefresh: () => Promise<void>;
}

export const AlertsPage: React.FC<AlertsPageProps> = ({
  alerts,
  canDecide,
  onDecide,
  onRefresh,
}) => {
  const [approvalReasons, setApprovalReasons] = useState<Record<number, string>>({});
  const [processingId, setProcessingId] = useState<number | null>(null);
  const [feedback, setFeedback] = useState<{ text: string; type: "success" | "error" } | null>(
    null
  );

  const pendingAlerts = alerts.filter((a) => a.status === "pending");
  const historicalAlerts = alerts.filter((a) => a.status !== "pending");

  const handleAction = async (alertId: number, action: "approve" | "reject") => {
    const reason = (approvalReasons[alertId] || "").trim();
    if (!reason) {
      setFeedback({
        text: `Please enter a operational justification before ${action}ing this warning.`,
        type: "error",
      });
      return;
    }

    setProcessingId(alertId);
    setFeedback(null);
    try {
      await onDecide(alertId, action, reason);
      setApprovalReasons((prev) => {
        const next = { ...prev };
        delete next[alertId];
        return next;
      });
      setFeedback({
        text:
          action === "approve"
            ? `Warning #${alertId} successfully authorized: dispatched to coordinator and broadcast to registered community phone numbers in the database.`
            : `Warning #${alertId} rejected and logged.`,
        type: "success",
      });
      await onRefresh();
    } catch (err) {
      setFeedback({
        text: err instanceof Error ? err.message : `Failed to ${action} warning.`,
        type: "error",
      });
    } finally {
      setProcessingId(null);
    }
  };

  const formatDate = (isoString?: string | null) => {
    if (!isoString) return "—";
    const d = new Date(isoString);
    return d.toLocaleString("en-GB", {
      day: "2-digit",
      month: "short",
      hour: "2-digit",
      minute: "2-digit",
    });
  };

  return (
    <div className="eoc-page">
      <header className="eoc-page-header">
        <div>
          <span className="eoc-eyebrow">EMERGENCY DISSEMINATION CONSOLE</span>
          <h1 className="eoc-page-title">Early Warnings & SMS Dispatch</h1>
        </div>
        <div className="eoc-header-controls">
          <div className="stat-pill-group">
            <span className="stat-pill">
              Pending: <strong>{pendingAlerts.length}</strong>
            </span>
            <span className="stat-pill">
              Dispatched: <strong>{historicalAlerts.filter((a) => a.status === "sent").length}</strong>
            </span>
          </div>
        </div>
      </header>

      {feedback ? (
        <div className={`eoc-banner ${feedback.type === "success" ? "banner-success" : "banner-danger"}`}>
          {feedback.type === "success" ? <CheckCircle2 size={16} /> : <AlertCircle size={16} />}
          <span>{feedback.text}</span>
        </div>
      ) : null}

      {/* Section 1: Pending Authorizations Queue */}
      <div className="eoc-panel" style={{ marginBottom: "22px" }}>
        <div className="eoc-panel-header">
          <div>
            <span className="panel-kicker">HUMAN-IN-THE-LOOP AUTHORIZATION</span>
            <h3>Pending Warning Queue ({pendingAlerts.length})</h3>
            <p className="text-muted">
              Warnings triggered by the forecasting engine remain queued until an authorized rescue coordinator confirms the message.
              Upon authorization, the alert is dispatched to coordinators and broadcast to all active community phone numbers stored in the database.
            </p>
          </div>
        </div>

        <div className="eoc-panel-body">
          {pendingAlerts.length === 0 ? (
            <div className="queue-empty-box">
              <CheckCircle2 size={24} className="text-success" />
              <span>Queue is clear. No flood warnings are currently pending authorization.</span>
            </div>
          ) : (
            <div className="alert-cards-grid">
              {pendingAlerts.map((alert) => (
                <div className="alert-approval-card" key={alert.id}>
                  <div className="card-top">
                    <div className="card-top-left">
                      <StatusBadge type="risk" value={alert.risk_level} size="sm" />
                      <span className="device-code">Node: {alert.device_id}</span>
                      <span className="recipient-phone">To: {alert.recipient_phone}</span>
                    </div>
                    <span className="queued-time">Queued: {formatDate(alert.queued_at)}</span>
                  </div>

                  <div className="sms-preview-box">
                    <div className="sms-lang-section">
                      <span className="lang-label">Shona SMS:</span>
                      <p className="sms-shona-text">{alert.message_shona}</p>
                    </div>
                    <div className="sms-lang-section">
                      <span className="lang-label">English SMS:</span>
                      <p className="sms-english-text">{alert.message_english}</p>
                    </div>
                  </div>

                  {canDecide ? (
                    <div className="approval-action-row">
                      <div className="reason-field-wrap">
                        <label htmlFor={`reason-${alert.id}`}>Authorization / Rejection Reason:</label>
                        <input
                          id={`reason-${alert.id}`}
                          type="text"
                          placeholder="e.g. River level crossed 180cm, corroborated by community reports"
                          value={approvalReasons[alert.id] || ""}
                          onChange={(e) =>
                            setApprovalReasons((prev) => ({ ...prev, [alert.id]: e.target.value }))
                          }
                          className="eoc-input"
                          disabled={processingId === alert.id}
                        />
                      </div>
                      <div className="action-buttons-group">
                        <button
                          type="button"
                          className="btn btn-primary btn-sm"
                          onClick={() => handleAction(alert.id, "approve")}
                          disabled={processingId === alert.id}
                        >
                          <Send size={13} />
                          <span>{processingId === alert.id ? "Sending…" : "Approve & Dispatch"}</span>
                        </button>
                        <button
                          type="button"
                          className="btn btn-danger btn-sm"
                          onClick={() => handleAction(alert.id, "reject")}
                          disabled={processingId === alert.id}
                        >
                          <XCircle size={13} />
                          <span>Reject</span>
                        </button>
                      </div>
                    </div>
                  ) : (
                    <p className="text-muted" style={{ fontSize: "0.85rem", margin: "8px 0 0" }}>
                      Read-only mode: Only coordinators or admins can approve warnings.
                    </p>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* Section 2: Dispatched Warnings Audit Trail */}
      <div className="eoc-panel">
        <div className="eoc-panel-header">
          <div>
            <span className="panel-kicker">AUDIT TRAIL</span>
            <h3>Dispatched & Resolved Warnings Log</h3>
          </div>
        </div>

        {historicalAlerts.length === 0 ? (
          <p className="text-muted" style={{ padding: "16px 20px" }}>
            No resolved or dispatched alerts on file yet.
          </p>
        ) : (
          <div className="table-responsive">
            <table className="eoc-table">
              <thead>
                <tr>
                  <th>ID</th>
                  <th>Node</th>
                  <th>Risk</th>
                  <th>Status</th>
                  <th>Recipient</th>
                  <th>Dispatched At</th>
                  <th>Justification / Reason</th>
                  <th>Message SID / Ref</th>
                </tr>
              </thead>
              <tbody>
                {historicalAlerts.map((alert) => (
                  <tr key={alert.id}>
                    <td>#{alert.id}</td>
                    <td><code>{alert.device_id}</code></td>
                    <td>
                      <StatusBadge type="risk" value={alert.risk_level} size="sm" />
                    </td>
                    <td>
                      <StatusBadge type="alert" value={alert.status} size="sm" />
                    </td>
                    <td className="phone-cell">{alert.recipient_phone}</td>
                    <td className="time-cell">{formatDate(alert.sent_at || alert.approved_at)}</td>
                    <td className="reason-cell">{alert.approval_reason || "—"}</td>
                    <td className="sid-cell">
                      <code>{alert.sandbox_message_id || "LOCAL-MOCK"}</code>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
};
