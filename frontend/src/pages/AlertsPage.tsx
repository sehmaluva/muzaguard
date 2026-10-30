import React, { useState } from "react";
import {
  AlertCircle,
  Check,
  CheckCircle2,
  Copy,
  ExternalLink,
  RefreshCw,
  RotateCcw,
  Search,
  Send,
  Users,
  X,
  XCircle,
} from "lucide-react";
import { StatusBadge } from "../components/StatusBadge";
import { AlertDeliveryRecord, AlertRecord } from "../types";
import { api } from "../services/api";

interface AlertsPageProps {
  alerts: AlertRecord[];
  canDecide: boolean;
  onDecide: (alertId: number, action: "approve" | "reject", reason: string) => Promise<void>;
  onRefresh: () => Promise<void>;
  token?: string | null;
}

interface IncidentGroup {
  deviceId: string;
  riskLevel: string;
  explanation: string;
  messageShona: string;
  messageEnglish: string;
  queuedAt: string;
  alerts: AlertRecord[];
}

export const AlertsPage: React.FC<AlertsPageProps> = ({
  alerts,
  canDecide,
  onDecide,
  onRefresh,
  token,
}) => {
  const [approvalReasons, setApprovalReasons] = useState<Record<string, string>>({});
  const [processingStation, setProcessingStation] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<{ text: string; type: "success" | "error" } | null>(
    null
  );

  // Deliveries inspection modal state
  const [selectedAlert, setSelectedAlert] = useState<AlertRecord | null>(null);
  const [deliveries, setDeliveries] = useState<AlertDeliveryRecord[]>([]);
  const [loadingDeliveries, setLoadingDeliveries] = useState<boolean>(false);
  const [deliveryFilter, setDeliveryFilter] = useState<"all" | "sent" | "failed">("all");
  const [deliverySearch, setDeliverySearch] = useState<string>("");
  const [retrying, setRetrying] = useState<boolean>(false);
  const [retryNotice, setRetryNotice] = useState<{ text: string; type: "success" | "error" } | null>(null);
  const [copiedPhone, setCopiedPhone] = useState<string | null>(null);

  const pendingAlerts = alerts.filter((a) => a.status === "pending");
  const historicalAlerts = alerts.filter((a) => a.status !== "pending");

  // Group pending alerts by station incident so the coordinator authorizes a single broadcast
  const incidentGroups = pendingAlerts.reduce<Record<string, IncidentGroup>>((acc, alert) => {
    if (!acc[alert.device_id]) {
      acc[alert.device_id] = {
        deviceId: alert.device_id,
        riskLevel: alert.risk_level,
        explanation: alert.explanation || "Severe flood conditions detected.",
        messageShona: alert.message_shona || alert.message_sent,
        messageEnglish: alert.message_english || alert.message_sent,
        queuedAt: alert.queued_at || "",
        alerts: [],
      };
    }
    acc[alert.device_id].alerts.push(alert);
    return acc;
  }, {});

  const incidentList = Object.values(incidentGroups);

  const handleBroadcast = async (group: IncidentGroup, action: "approve" | "reject") => {
    const reason = (approvalReasons[group.deviceId] || "").trim();
    if (!reason) {
      setFeedback({
        text: `Please enter an operational justification before ${action}ing this warning broadcast.`,
        type: "error",
      });
      return;
    }

    setProcessingStation(group.deviceId);
    setFeedback(null);
    try {
      const targetAlert = group.alerts[0];
      if (token && action === "approve") {
        const res = await api.broadcast(token, {
          device_id: group.deviceId,
          alert_id: targetAlert.id,
          reason,
        });
        setFeedback({
          text: res.detail || `Authorized broadcast for node ${group.deviceId}.`,
          type: "success",
        });
      } else {
        await onDecide(targetAlert.id, action, reason);
        setFeedback({
          text: `Alert ${action}ed successfully for node ${group.deviceId}.`,
          type: "success",
        });
      }
      await onRefresh();
    } catch (err) {
      setFeedback({
        text: err instanceof Error ? err.message : `Failed to ${action} broadcast.`,
        type: "error",
      });
    } finally {
      setProcessingStation(null);
    }
  };

  const handleOpenDeliveries = async (alert: AlertRecord) => {
    setSelectedAlert(alert);
    setLoadingDeliveries(true);
    setDeliveryFilter("all");
    setDeliverySearch("");
    setRetryNotice(null);
    try {
      const data = await api.getAlertDeliveries(token ?? null, alert.id);
      setDeliveries(data);
    } catch (err) {
      setDeliveries([]);
    } finally {
      setLoadingDeliveries(false);
    }
  };

  const handleRetryFailed = async () => {
    if (!selectedAlert) return;
    setRetrying(true);
    setRetryNotice(null);
    try {
      const res = await api.retryFailedAlert(token ?? null, selectedAlert.id);
      setRetryNotice({
        text: res.detail || `Retried failed deliveries: ${res.retried_success} sent, ${res.retried_fail} still failed.`,
        type: res.retried_success > 0 ? "success" : "error",
      });
      // Refresh deliveries
      const freshDeliveries = await api.getAlertDeliveries(token ?? null, selectedAlert.id);
      setDeliveries(freshDeliveries);
      await onRefresh();
    } catch (err) {
      setRetryNotice({
        text: err instanceof Error ? err.message : "Failed to retry deliveries.",
        type: "error",
      });
    } finally {
      setRetrying(false);
    }
  };

  const handleCopyPhone = (phone: string) => {
    navigator.clipboard.writeText(phone);
    setCopiedPhone(phone);
    setTimeout(() => setCopiedPhone(null), 2000);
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

  // Filtered deliveries inside the inspection modal
  const filteredDeliveries = deliveries.filter((d) => {
    if (deliveryFilter === "sent" && d.status !== "sent") return false;
    if (deliveryFilter === "failed" && d.status !== "failed") return false;
    if (deliverySearch.trim()) {
      const q = deliverySearch.toLowerCase().trim();
      const matchPhone = d.recipient_phone.toLowerCase().includes(q);
      const matchName = (d.recipient_name || "").toLowerCase().includes(q);
      if (!matchPhone && !matchName) return false;
    }
    return true;
  });

  const succeededCount = deliveries.filter((d) => d.status === "sent").length;
  const failedCount = deliveries.filter((d) => d.status === "failed").length;

  return (
    <div className="eoc-page">
      {/* Page Header */}
      <header className="eoc-page-header">
        <div>
          <span className="eoc-eyebrow">HUMAN-IN-THE-LOOP DISPATCH AUTHORIZATION</span>
          <h1 className="eoc-page-title">Early Warnings & Community Broadcasts</h1>
        </div>
        <div className="eoc-header-controls">
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            onClick={onRefresh}
            title="Refresh alerts"
          >
            <RefreshCw size={14} />
            <span>Refresh</span>
          </button>
        </div>
      </header>

      {feedback && (
        <div className={`eoc-banner banner-${feedback.type}`} role="alert" style={{ marginBottom: "20px" }}>
          {feedback.type === "success" ? <CheckCircle2 size={18} /> : <AlertCircle size={18} />}
          <div className="banner-content">{feedback.text}</div>
        </div>
      )}

      {/* Section 1: Pending Incident Broadcasts */}
      <div className="eoc-panel" style={{ marginBottom: "24px" }}>
        <div className="eoc-panel-header">
          <div>
            <span className="panel-kicker">INCIDENT QUEUE</span>
            <h3>Pending Flood Warning Broadcasts ({incidentList.length} Station Events)</h3>
          </div>
        </div>

        <div className="alerts-container" style={{ padding: "16px 20px" }}>
          {incidentList.length === 0 ? (
            <div className="eoc-empty-state">
              <CheckCircle2 size={36} className="text-emerald" />
              <h3>No Emergency Warnings Queued</h3>
              <p className="text-muted">
                River conditions are within normal limits across all sensor telemetry nodes.
              </p>
            </div>
          ) : (
            <div className="incident-grid" style={{ display: "grid", gap: "16px" }}>
              {incidentList.map((group) => {
                const isProcessing = processingStation === group.deviceId;
                const totalReceivers = group.alerts[0]?.total_recipients || 1;

                return (
                  <div
                    key={group.deviceId}
                    className={`eoc-card incident-card ${
                      group.riskLevel === "high" ? "border-danger" : "border-warning"
                    }`}
                    style={{ padding: "20px" }}
                  >
                    <div className="incident-header" style={{ display: "flex", justifyContent: "space-between", marginBottom: "14px", flexWrap: "wrap", gap: "10px" }}>
                      <div style={{ display: "flex", alignItems: "center", gap: "10px" }}>
                        <span className="node-pill">Station: {group.deviceId}</span>
                        <StatusBadge type="risk" value={group.riskLevel} />
                        <span
                          className="badge"
                          style={{ backgroundColor: "#dbeafe", color: "#1e40af", display: "inline-flex", alignItems: "center", gap: "4px" }}
                        >
                          <Users size={12} />
                          Broadcast Reach: {totalReceivers} Community Receivers
                        </span>
                      </div>
                      <span className="queued-time text-muted" style={{ fontSize: "0.8rem" }}>
                        Queued: {formatDate(group.queuedAt)}
                      </span>
                    </div>

                    <p className="threat-explanation" style={{ margin: "0 0 14px", fontSize: "0.88rem", fontWeight: 500 }}>
                      <strong>Threat Condition:</strong> {group.explanation}
                    </p>

                    {/* Differentiated English and Shona Alert Previews */}
                    <div
                      className="sms-preview-box"
                      style={{
                        backgroundColor: "#f8fafc",
                        border: "1px solid #e2e8f0",
                        borderRadius: "8px",
                        padding: "14px",
                        marginBottom: "16px",
                      }}
                    >
                      <div style={{ marginBottom: "10px" }}>
                        <span style={{ fontSize: "0.75rem", fontWeight: 700, color: "var(--text-muted)", textTransform: "uppercase", letterSpacing: "0.05em" }}>
                          English SMS & WhatsApp (Default):
                        </span>
                        <p style={{ margin: "4px 0 0", fontSize: "0.85rem", color: "#0f172a", lineHeight: 1.45 }}>
                          {group.messageEnglish}
                        </p>
                      </div>
                      <div>
                        <span style={{ fontSize: "0.75rem", fontWeight: 700, color: "var(--text-muted)", textTransform: "uppercase", letterSpacing: "0.05em" }}>
                          ChiShona SMS & WhatsApp (Shona Subscribers):
                        </span>
                        <p style={{ margin: "4px 0 0", fontSize: "0.85rem", color: "#0f172a", lineHeight: 1.45 }}>
                          {group.messageShona}
                        </p>
                      </div>
                    </div>

                    {canDecide ? (
                      <div className="approval-action-row" style={{ display: "flex", flexDirection: "column", gap: "10px" }}>
                        <div>
                          <label
                            htmlFor={`reason-${group.deviceId}`}
                            style={{ display: "block", fontSize: "0.8rem", fontWeight: 600, marginBottom: "4px" }}
                          >
                            Civil Protection Operational Justification (Required for Audit):
                          </label>
                          <input
                            id={`reason-${group.deviceId}`}
                            type="text"
                            className="form-input"
                            style={{ width: "100%" }}
                            placeholder="e.g., Hydrology telemetry verified; threshold breached at Chadereka bridge."
                            value={approvalReasons[group.deviceId] || ""}
                            onChange={(e) =>
                              setApprovalReasons((prev) => ({
                                ...prev,
                                [group.deviceId]: e.target.value,
                              }))
                            }
                          />
                        </div>

                        <div style={{ display: "flex", gap: "10px", marginTop: "4px" }}>
                          <button
                            type="button"
                            className="btn btn-primary btn-sm"
                            disabled={isProcessing}
                            onClick={() => handleBroadcast(group, "approve")}
                          >
                            <Send size={14} className={isProcessing ? "spin" : ""} />
                            <span>
                              {isProcessing ? "Authorizing & Broadcasting..." : `Authorize & Broadcast to All (${totalReceivers} Receivers)`}
                            </span>
                          </button>
                          <button
                            type="button"
                            className="btn btn-danger btn-sm"
                            disabled={isProcessing}
                            onClick={() => handleBroadcast(group, "reject")}
                          >
                            <XCircle size={14} />
                            <span>Reject & Cancel Broadcast</span>
                          </button>
                        </div>
                      </div>
                    ) : (
                      <p className="text-muted" style={{ fontSize: "0.8rem", margin: 0 }}>
                        Viewing mode: Coordinator credentials required to authorize flood warning broadcasts.
                      </p>
                    )}
                  </div>
                );
              })}
            </div>
          )}
        </div>
      </div>

      {/* Section 2: Dispatched Warnings Audit Trail (One Row Per Alert Broadcast Event) */}
      <div className="eoc-panel">
        <div className="eoc-panel-header">
          <div>
            <span className="panel-kicker">BROADCAST AUDIT LOG</span>
            <h3>Dispatched & Resolved Flood Alert Events ({historicalAlerts.length})</h3>
            <p className="text-muted" style={{ margin: "4px 0 0", fontSize: "0.82rem" }}>
              Each alert represents a single broadcast campaign. Click any alert to inspect individual recipient deliveries and retry failures.
            </p>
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
                  <th>ALERT ID</th>
                  <th>TELEMETRY NODE</th>
                  <th>RISK THREAT</th>
                  <th>TOTAL RECEIVERS</th>
                  <th>DELIVERY OUTCOME</th>
                  <th>STATUS</th>
                  <th>DISPATCHED AT</th>
                  <th>OPERATIONAL REASON</th>
                  <th style={{ textAlign: "right" }}>DELIVERY AUDIT</th>
                </tr>
              </thead>
              <tbody>
                {historicalAlerts.map((alert) => {
                  const total = alert.total_recipients || (alert.succeeded_count || 0) + (alert.failed_count || 0) || 1;
                  const succeeded = alert.succeeded_count ?? (alert.status === "sent" ? total : 0);
                  const failed = alert.failed_count ?? 0;

                  return (
                    <tr
                      key={alert.id}
                      style={{ cursor: "pointer" }}
                      onClick={() => handleOpenDeliveries(alert)}
                    >
                      <td>
                        <strong>#{alert.id}</strong>
                      </td>
                      <td>
                        <code style={{ fontSize: "0.82rem", fontWeight: 600 }}>{alert.device_id}</code>
                      </td>
                      <td>
                        <StatusBadge type="risk" value={alert.risk_level} size="sm" />
                      </td>
                      <td>
                        <span style={{ fontSize: "0.85rem", fontWeight: 600 }}>
                          {total.toLocaleString()} recipients
                        </span>
                      </td>
                      <td>
                        <div style={{ display: "inline-flex", gap: "6px", alignItems: "center" }}>
                          {succeeded > 0 && (
                            <span
                              className="badge"
                              style={{ backgroundColor: "#dcfce7", color: "#15803d", fontSize: "0.75rem" }}
                            >
                              ✓ {succeeded.toLocaleString()} Sent
                            </span>
                          )}
                          {failed > 0 && (
                            <span
                              className="badge"
                              style={{ backgroundColor: "#fee2e2", color: "#b91c1c", fontSize: "0.75rem" }}
                            >
                              ✗ {failed.toLocaleString()} Failed
                            </span>
                          )}
                          {succeeded === 0 && failed === 0 && (
                            <span className="badge badge-muted">Pending Delivery</span>
                          )}
                        </div>
                      </td>
                      <td>
                        <StatusBadge type="alert" value={alert.status} size="sm" />
                      </td>
                      <td className="time-cell" style={{ fontSize: "0.78rem" }}>
                        {formatDate(alert.sent_at || alert.approved_at || alert.created_at)}
                      </td>
                      <td style={{ fontSize: "0.8rem", maxWidth: "240px", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                        {alert.approval_reason || "—"}
                      </td>
                      <td style={{ textAlign: "right" }}>
                        <button
                          type="button"
                          className="btn btn-secondary btn-sm"
                          style={{ padding: "4px 8px", fontSize: "0.75rem" }}
                          onClick={(e) => {
                            e.stopPropagation();
                            handleOpenDeliveries(alert);
                          }}
                        >
                          <span>Inspect Deliveries</span>
                          <ExternalLink size={12} style={{ display: "inline", verticalAlign: "-2px", marginLeft: 4 }} />
                        </button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* MODAL: INSPECT INDIVIDUAL RECIPIENT DELIVERIES FOR ONE ALERT */}
      {selectedAlert && (
        <div
          style={{
            position: "fixed",
            top: 0,
            left: 0,
            right: 0,
            bottom: 0,
            backgroundColor: "rgba(15, 23, 42, 0.6)",
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            zIndex: 9999,
            padding: "20px",
          }}
          onClick={() => setSelectedAlert(null)}
        >
          <div
            className="eoc-panel"
            style={{
              width: "100%",
              maxWidth: "880px",
              maxHeight: "90vh",
              overflowY: "auto",
              padding: "24px 28px",
              boxShadow: "0 25px 50px -12px rgba(0, 0, 0, 0.25)",
            }}
            onClick={(e) => e.stopPropagation()}
          >
            {/* Modal Header */}
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", marginBottom: "16px" }}>
              <div>
                <div style={{ display: "flex", alignItems: "center", gap: "8px", marginBottom: "4px" }}>
                  <h3 style={{ margin: 0, fontSize: "1.2rem" }}>
                    Alert #{selectedAlert.id} Deliveries Breakdown
                  </h3>
                  <StatusBadge type="risk" value={selectedAlert.risk_level} size="sm" />
                  <code style={{ fontSize: "0.85rem" }}>Station: {selectedAlert.device_id}</code>
                </div>
                <p style={{ margin: 0, fontSize: "0.82rem", color: "var(--text-muted)" }}>
                  Dispatched on {formatDate(selectedAlert.sent_at || selectedAlert.approved_at)}.
                  Operational reason: {selectedAlert.approval_reason || "Flood threshold breached."}
                </p>
              </div>
              <button
                type="button"
                onClick={() => setSelectedAlert(null)}
                style={{ background: "none", border: "none", cursor: "pointer", padding: "4px" }}
              >
                <X size={20} className="text-muted" />
              </button>
            </div>

            {/* Delivery Stats Bar */}
            <div
              style={{
                display: "grid",
                gridTemplateColumns: "1fr 1fr 1fr",
                gap: "12px",
                marginBottom: "18px",
              }}
            >
              <div className="eoc-panel" style={{ padding: "12px 16px" }}>
                <span style={{ fontSize: "0.72rem", color: "var(--text-muted)", fontWeight: 700, textTransform: "uppercase" }}>
                  TOTAL TARGET RECEIVERS
                </span>
                <div style={{ fontSize: "1.3rem", fontWeight: 800 }}>
                  {deliveries.length > 0 ? deliveries.length : selectedAlert.total_recipients || 1}
                </div>
              </div>

              <div className="eoc-panel" style={{ padding: "12px 16px" }}>
                <span style={{ fontSize: "0.72rem", color: "var(--accent-emerald)", fontWeight: 700, textTransform: "uppercase" }}>
                  SUCCESSFULLY DELIVERED
                </span>
                <div style={{ fontSize: "1.3rem", fontWeight: 800, color: "var(--accent-emerald)" }}>
                  {succeededCount > 0 ? succeededCount : selectedAlert.succeeded_count || (selectedAlert.status === "sent" ? 1 : 0)}
                </div>
              </div>

              <div className="eoc-panel" style={{ padding: "12px 16px" }}>
                <span style={{ fontSize: "0.72rem", color: failedCount > 0 ? "var(--accent-danger, #ef4444)" : "var(--text-muted)", fontWeight: 700, textTransform: "uppercase" }}>
                  FAILED DELIVERIES
                </span>
                <div style={{ fontSize: "1.3rem", fontWeight: 800, color: failedCount > 0 ? "var(--accent-danger, #ef4444)" : "inherit" }}>
                  {failedCount}
                </div>
              </div>
            </div>

            {retryNotice && (
              <div className={`eoc-banner banner-${retryNotice.type}`} style={{ marginBottom: "14px" }}>
                {retryNotice.type === "success" ? <CheckCircle2 size={16} /> : <AlertCircle size={16} />}
                <div className="banner-content">{retryNotice.text}</div>
              </div>
            )}

            {/* Filters and Actions Bar */}
            <div
              style={{
                display: "flex",
                flexWrap: "wrap",
                gap: "10px",
                justifyContent: "space-between",
                alignItems: "center",
                marginBottom: "14px",
              }}
            >
              {/* Filter tabs */}
              <div className="eoc-pill-tabs">
                <button
                  type="button"
                  className={`pill-tab ${deliveryFilter === "all" ? "active" : ""}`}
                  onClick={() => setDeliveryFilter("all")}
                >
                  All ({deliveries.length})
                </button>
                <button
                  type="button"
                  className={`pill-tab ${deliveryFilter === "sent" ? "active" : ""}`}
                  onClick={() => setDeliveryFilter("sent")}
                >
                  Delivered ({succeededCount})
                </button>
                <button
                  type="button"
                  className={`pill-tab ${deliveryFilter === "failed" ? "active" : ""}`}
                  onClick={() => setDeliveryFilter("failed")}
                >
                  Failed ({failedCount})
                </button>
              </div>

              {/* Search and Retry */}
              <div style={{ display: "flex", gap: "8px", alignItems: "center" }}>
                <div className="search-box" style={{ maxWidth: "240px" }}>
                  <Search size={14} className="search-icon" />
                  <input
                    type="text"
                    className="search-input"
                    placeholder="Search phone or name..."
                    style={{ fontSize: "0.8rem", padding: "6px 28px" }}
                    value={deliverySearch}
                    onChange={(e) => setDeliverySearch(e.target.value)}
                  />
                  {deliverySearch && (
                    <button
                      type="button"
                      onClick={() => setDeliverySearch("")}
                      style={{ background: "none", border: "none", cursor: "pointer", padding: "4px" }}
                    >
                      <X size={12} className="text-muted" />
                    </button>
                  )}
                </div>

                {failedCount > 0 && canDecide && (
                  <button
                    type="button"
                    className="btn btn-danger btn-sm"
                    disabled={retrying}
                    onClick={handleRetryFailed}
                    title="Retry dispatching only to failed recipients"
                  >
                    <RotateCcw size={14} className={retrying ? "spin" : ""} />
                    <span>{retrying ? "Retrying..." : `Retry ${failedCount} Failed`}</span>
                  </button>
                )}
              </div>
            </div>

            {/* Deliveries Table */}
            {loadingDeliveries ? (
              <div style={{ textAlign: "center", padding: "40px 0", color: "var(--text-muted)" }}>
                <RefreshCw size={24} className="spin" style={{ marginBottom: "8px" }} />
                <div>Loading delivery dispatches...</div>
              </div>
            ) : filteredDeliveries.length === 0 ? (
              <div
                style={{
                  textAlign: "center",
                  padding: "36px 20px",
                  backgroundColor: "#f8fafc",
                  borderRadius: "8px",
                  border: "1px dashed #cbd5e1",
                }}
              >
                <Users size={32} className="text-muted" style={{ marginBottom: "8px" }} />
                <h4 style={{ margin: "0 0 4px", fontSize: "0.95rem" }}>
                  {deliveryFilter === "failed"
                    ? "No Failed Deliveries!"
                    : deliveryFilter === "sent"
                    ? "No Succeeded Deliveries Found"
                    : "No Delivery Records on File"}
                </h4>
                <p style={{ margin: 0, fontSize: "0.8rem", color: "var(--text-muted)" }}>
                  {deliveryFilter === "failed"
                    ? "All community recipients were delivered successfully by the communication gateways."
                    : "Deliveries appear here once the alert is authorized and dispatched."}
                </p>
              </div>
            ) : (
              <div className="table-responsive" style={{ maxHeight: "420px", overflowY: "auto" }}>
                <table className="eoc-table">
                  <thead>
                    <tr>
                      <th>RECIPIENT</th>
                      <th>PHONE NUMBER</th>
                      <th>CHANNEL</th>
                      <th>LANG</th>
                      <th>DELIVERY STATUS</th>
                      <th>DISPATCH SID / ERROR</th>
                      <th>TIME</th>
                    </tr>
                  </thead>
                  <tbody>
                    {filteredDeliveries.map((d) => {
                      const isCopied = copiedPhone === d.recipient_phone;
                      const isSuccess = d.status === "sent";

                      return (
                        <tr key={d.id}>
                          <td>
                            <strong style={{ fontSize: "0.85rem", display: "block" }}>
                              {d.recipient_name || "Community Member"}
                            </strong>
                          </td>
                          <td>
                            <div style={{ display: "inline-flex", alignItems: "center", gap: "6px" }}>
                              <code style={{ fontSize: "0.82rem", fontWeight: 600 }}>{d.recipient_phone}</code>
                              <button
                                type="button"
                                onClick={() => handleCopyPhone(d.recipient_phone)}
                                title={isCopied ? "Copied!" : "Copy"}
                                style={{
                                  background: "none",
                                  border: "none",
                                  cursor: "pointer",
                                  padding: "2px",
                                  color: isCopied ? "var(--accent-emerald)" : "var(--text-muted)",
                                }}
                              >
                                {isCopied ? <Check size={13} /> : <Copy size={12} />}
                              </button>
                            </div>
                          </td>
                          <td>
                            <span
                              className={`badge badge-sm ${
                                d.channel === "whatsapp" ? "badge-whatsapp" : "badge-sms"
                              }`}
                            >
                              {d.channel === "whatsapp" ? "WhatsApp" : "SMS"}
                            </span>
                          </td>
                          <td>
                            <span style={{ fontSize: "0.78rem", fontWeight: 600, textTransform: "uppercase" }}>
                              {d.language === "sn" ? "Shona" : "English"}
                            </span>
                          </td>
                          <td>
                            {isSuccess ? (
                              <span
                                style={{
                                  display: "inline-flex",
                                  alignItems: "center",
                                  gap: "4px",
                                  fontSize: "0.78rem",
                                  fontWeight: 600,
                                  color: "var(--accent-emerald)",
                                }}
                              >
                                <CheckCircle2 size={13} />
                                Delivered
                              </span>
                            ) : (
                              <span
                                style={{
                                  display: "inline-flex",
                                  alignItems: "center",
                                  gap: "4px",
                                  fontSize: "0.78rem",
                                  fontWeight: 600,
                                  color: "#ef4444",
                                }}
                              >
                                <XCircle size={13} />
                                Failed
                              </span>
                            )}
                          </td>
                          <td style={{ fontSize: "0.78rem" }}>
                            {isSuccess ? (
                              <code style={{ fontSize: "0.75rem", color: "var(--text-muted)" }}>
                                {d.sandbox_message_id || "GATEWAY-OK"}
                              </code>
                            ) : (
                              <span style={{ color: "#ef4444" }}>
                                {d.error_message || "Network / Delivery Failure"}
                              </span>
                            )}
                          </td>
                          <td className="time-cell" style={{ fontSize: "0.75rem" }}>
                            {formatDate(d.sent_at || d.created_at)}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}

            <div style={{ marginTop: "18px", textAlign: "right" }}>
              <button
                type="button"
                className="btn btn-dark btn-sm"
                onClick={() => setSelectedAlert(null)}
              >
                Close
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
