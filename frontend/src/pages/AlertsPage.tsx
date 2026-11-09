import React, { useEffect, useMemo, useState } from "react";
import {
  AlertCircle,
  AlertTriangle,
  Check,
  CheckCircle2,
  Clock,
  Edit3,
  ExternalLink,
  MessageSquare,
  Radio,
  RefreshCw,
  RotateCcw,
  Save,
  Search,
  Send,
  ShieldCheck,
  Users,
  X,
  XCircle,
} from "lucide-react";
import { StatusBadge } from "../components/StatusBadge";
import { AlertDeliveryRecord, AlertRecord } from "../types";
import { api } from "../services/api";
import { Pagination } from "../components/Pagination";

function SmsChannelPanel({ token }: { token: string }) {
  const [primary, setPrimary] = useState("africastalking");
  const [secondary, setSecondary] = useState(false);
  const [note, setNote] = useState("");
  const [configured, setConfigured] = useState(false);
  const [message, setMessage] = useState("");

  useEffect(() => {
    let cancelled = false;
    api.smsChannels(token).then((row) => {
      if (cancelled) return;
      setPrimary(row.primary_provider);
      setSecondary(row.secondary_enabled);
      setNote(row.trial_note);
      setConfigured(row.twilio_configured);
    }).catch(() => {
      if (!cancelled) setMessage("SMS channel settings could not be loaded.");
    });
    return () => {
      cancelled = true;
    };
  }, [token]);

  const save = async (event: React.FormEvent) => {
    event.preventDefault();
    setMessage("");
    try {
      const row = await api.saveSmsChannels(token, {
        primary_provider: primary,
        secondary_enabled: secondary,
      });
      setPrimary(row.primary_provider);
      setSecondary(row.secondary_enabled);
      setConfigured(row.twilio_configured);
      setNote(row.trial_note);
      setMessage("Saved. A warning is sent only after a coordinator approves it.");
    } catch (err) {
      setMessage(err instanceof Error ? err.message : "The SMS setting could not be saved.");
    }
  };

  return (
    <form className="eoc-panel nodes-setup-form" onSubmit={save} aria-label="SMS providers" style={{ marginBottom: 16 }}>
      <h3>Public SMS providers</h3>
      <label>
        Primary provider
        <select value={primary} onChange={(event) => setPrimary(event.target.value)}>
          <option value="twilio">Twilio (primary)</option>
          <option value="africastalking">Africa's Talking</option>
        </select>
      </label>
      <label className="nodes-check">
        <input type="checkbox" checked={secondary} onChange={(event) => setSecondary(event.target.checked)} />
        Also send the same approved warning on the other provider
      </label>
      <p className="nodes-note">
        {configured ? "Twilio credentials are set." : "Twilio credentials are not set, so Twilio sends will be recorded as failed."}
        {" "}{note}
      </p>
      <button type="submit" className="btn btn-secondary">Save SMS providers</button>
      {message ? <p role="status">{message}</p> : null}
    </form>
  );
}

interface AlertsPageProps {
  alerts: AlertRecord[];
  canDecide: boolean;
  canViewPhones?: boolean;
  onDecide: (
    alertId: number,
    action: "approve" | "reject",
    reason: string,
    messages?: { message_english?: string; message_shona?: string }
  ) => Promise<void>;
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
  canViewPhones = false,
  onDecide,
  onRefresh,
  token,
}) => {
  const [approvalReasons, setApprovalReasons] = useState<Record<string, string>>({});
  const [processingStation, setProcessingStation] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<{ text: string; type: "success" | "error" } | null>(
    null
  );

  // Editable text message states per station incident
  const [editedEnglish, setEditedEnglish] = useState<Record<string, string>>({});
  const [editedShona, setEditedShona] = useState<Record<string, string>>({});
  const [editingMode, setEditingMode] = useState<Record<string, { en?: boolean; sn?: boolean }>>({});
  const [savingDirective, setSavingDirective] = useState<Record<string, boolean>>({});
  const [savedDirectiveNotice, setSavedDirectiveNotice] = useState<Record<string, string | null>>({});

  // Deliveries inspection modal state
  const [selectedAlert, setSelectedAlert] = useState<AlertRecord | null>(null);
  const [deliveries, setDeliveries] = useState<AlertDeliveryRecord[]>([]);
  const [loadingDeliveries, setLoadingDeliveries] = useState<boolean>(false);
  const [deliveryFilter, setDeliveryFilter] = useState<"all" | "sent" | "failed">("all");
  const [deliverySearch, setDeliverySearch] = useState<string>("");
  const [retrying, setRetrying] = useState<boolean>(false);
  const [retryNotice, setRetryNotice] = useState<{ text: string; type: "success" | "error" } | null>(null);

  // Audit log pagination
  const [auditPage, setAuditPage] = useState<number>(1);
  const [auditPageSize, setAuditPageSize] = useState<number>(10);

  // Deliveries modal pagination
  const [deliveryPage, setDeliveryPage] = useState<number>(1);
  const [deliveryPageSize, setDeliveryPageSize] = useState<number>(25);

  const pendingAlerts = alerts.filter((a) => a.status === "pending");
  const historicalAlerts = alerts.filter((a) => a.status !== "pending");

  const paginatedHistoricalAlerts = useMemo(() => {
    const start = (auditPage - 1) * auditPageSize;
    return historicalAlerts.slice(start, start + auditPageSize);
  }, [historicalAlerts, auditPage, auditPageSize]);

  // Group pending alerts by station incident so the coordinator authorizes a single broadcast
  const incidentGroups = pendingAlerts.reduce<Record<string, IncidentGroup>>((acc, alert) => {
    if (!acc[alert.device_id]) {
      acc[alert.device_id] = {
        deviceId: alert.device_id,
        riskLevel: alert.risk_level,
        explanation: alert.explanation || "Severe hydrological flood conditions detected.",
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

  const getActiveEnglish = (group: IncidentGroup) => {
    return editedEnglish[group.deviceId] ?? group.messageEnglish;
  };

  const getActiveShona = (group: IncidentGroup) => {
    return editedShona[group.deviceId] ?? group.messageShona;
  };

  const isCustomizedEnglish = (group: IncidentGroup) => {
    return (
      editedEnglish[group.deviceId] !== undefined &&
      editedEnglish[group.deviceId] !== group.messageEnglish
    );
  };

  const isCustomizedShona = (group: IncidentGroup) => {
    return (
      editedShona[group.deviceId] !== undefined &&
      editedShona[group.deviceId] !== group.messageShona
    );
  };

  const startEditing = (deviceId: string, lang: "en" | "sn", initialVal: string) => {
    if (lang === "en" && editedEnglish[deviceId] === undefined) {
      setEditedEnglish((prev) => ({ ...prev, [deviceId]: initialVal }));
    }
    if (lang === "sn" && editedShona[deviceId] === undefined) {
      setEditedShona((prev) => ({ ...prev, [deviceId]: initialVal }));
    }
    setEditingMode((prev) => ({
      ...prev,
      [deviceId]: { ...prev[deviceId], [lang]: true },
    }));
  };

  const stopEditing = (deviceId: string, lang: "en" | "sn") => {
    setEditingMode((prev) => ({
      ...prev,
      [deviceId]: { ...prev[deviceId], [lang]: false },
    }));
  };

  const resetToDefault = (group: IncidentGroup, lang: "en" | "sn") => {
    if (lang === "en") {
      setEditedEnglish((prev) => {
        const next = { ...prev };
        delete next[group.deviceId];
        return next;
      });
    } else {
      setEditedShona((prev) => {
        const next = { ...prev };
        delete next[group.deviceId];
        return next;
      });
    }
    stopEditing(group.deviceId, lang);
  };

  const saveDirective = async (group: IncidentGroup, lang?: "en" | "sn") => {
    if (!token) return;
    const targetAlert = group.alerts[0];
    if (!targetAlert) return;

    setSavingDirective((prev) => ({ ...prev, [group.deviceId]: true }));
    try {
      const enText = getActiveEnglish(group);
      const snText = getActiveShona(group);

      await api.updateAlert(token, targetAlert.id, {
        message_english: enText,
        message_shona: snText,
      });

      if (lang) {
        stopEditing(group.deviceId, lang);
      } else {
        setEditingMode((prev) => ({ ...prev, [group.deviceId]: { en: false, sn: false } }));
      }

      setSavedDirectiveNotice((prev) => ({
        ...prev,
        [group.deviceId]: "Custom message saved to dispatch database.",
      }));
      setTimeout(() => {
        setSavedDirectiveNotice((prev) => ({ ...prev, [group.deviceId]: null }));
      }, 4000);

      await onRefresh();
    } catch (err) {
      setFeedback({
        text: err instanceof Error ? err.message : "Failed to update warning message.",
        type: "error",
      });
    } finally {
      setSavingDirective((prev) => ({ ...prev, [group.deviceId]: false }));
    }
  };

  const handleBroadcast = async (group: IncidentGroup, action: "approve" | "reject") => {
    const reason = (approvalReasons[group.deviceId] || "").trim();
    if (!reason) {
      setFeedback({
        text: `Please enter an operational justification before ${
          action === "approve" ? "authorizing this warning broadcast" : "dismissing this incident"
        }.`,
        type: "error",
      });
      return;
    }

    setProcessingStation(group.deviceId);
    setFeedback(null);
    try {
      const targetAlert = group.alerts[0];
      const enText = getActiveEnglish(group);
      const snText = getActiveShona(group);

      if (token && action === "approve") {
        const res = await api.broadcast(token, {
          device_id: group.deviceId,
          alert_id: targetAlert.id,
          reason,
          message_english: enText,
          message_shona: snText,
        });
        setFeedback({
          text:
            res.detail ||
            `Authorized emergency broadcast for station node ${group.deviceId}. Multi-channel dispatches initiated.`,
          type: "success",
        });
      } else {
        await onDecide(targetAlert.id, action, reason, {
          message_english: enText,
          message_shona: snText,
        });
        setFeedback({
          text:
            action === "approve"
              ? `Authorized emergency broadcast for station node ${group.deviceId}.`
              : `Incident dismissed and false alarm logged for station node ${group.deviceId}.`,
          type: "success",
        });
      }
      await onRefresh();
    } catch (err) {
      setFeedback({
        text:
          err instanceof Error
            ? err.message
            : `Failed to ${action === "approve" ? "authorize broadcast" : "dismiss incident"}.`,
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
    setDeliveryPage(1);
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
      const successCount = res.retried_success ?? 0;
      const failCount = res.retried_fail ?? 0;
      setRetryNotice({
        text:
          res.detail ||
          `${successCount} ${successCount === 1 ? "delivery" : "deliveries"} successfully re-transmitted.${
            failCount > 0 ? ` ${failCount} still pending/failed.` : " All failed recipients delivered."
          }`,
        type: successCount > 0 ? "success" : "error",
      });
      // Refresh deliveries
      const freshDeliveries = await api.getAlertDeliveries(token ?? null, selectedAlert.id);
      setDeliveries(freshDeliveries);
      await onRefresh();
    } catch (err) {
      setRetryNotice({
        text: err instanceof Error ? err.message : "Failed to re-transmit failed deliveries.",
        type: "error",
      });
    } finally {
      setRetrying(false);
    }
  };

  const formatDate = (isoString?: string | null) => {
    if (!isoString) return "—";
    const d = new Date(isoString);
    return d.toLocaleString("en-GB", {
      day: "2-digit",
      month: "short",
      year: "numeric",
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

  useEffect(() => {
    setDeliveryPage(1);
  }, [deliveryFilter, deliverySearch]);

  const paginatedDeliveries = useMemo(() => {
    const start = (deliveryPage - 1) * deliveryPageSize;
    return filteredDeliveries.slice(start, start + deliveryPageSize);
  }, [filteredDeliveries, deliveryPage, deliveryPageSize]);

  const succeededCount = deliveries.filter((d) => d.status === "sent").length;
  const failedCount = deliveries.filter((d) => d.status === "failed").length;

  return (
    <div className="eoc-page">
      {/* Executive EOC Header */}
      <header className="eoc-page-header">
        <div>
          <span className="eoc-eyebrow">DEPARTMENT OF CIVIL PROTECTION • FLOOD EMERGENCY DISPATCH CONSOLE</span>
          <h1 className="eoc-page-title">Emergency Broadcasts & Incident Authorization Queue</h1>
        </div>
        <div className="eoc-header-controls">
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            onClick={onRefresh}
            title="Refresh hydrological telemetry and incident status"
          >
            <RefreshCw size={14} />
            <span>Refresh Queue</span>
          </button>
        </div>
      </header>
      {canDecide && token ? <SmsChannelPanel token={token} /> : null}

      {/* Operational Feedback Banner */}
      {feedback && (
        <div className={`eoc-banner banner-${feedback.type}`} role="alert" style={{ marginBottom: "20px" }}>
          {feedback.type === "success" ? <CheckCircle2 size={18} /> : <AlertCircle size={18} />}
          <div className="banner-content">{feedback.text}</div>
        </div>
      )}

      {/* Section 1: Active Incident Dispatch Queue */}
      <div className="eoc-panel" style={{ marginBottom: "24px" }}>
        <div className="eoc-panel-header">
          <div>
            <span className="panel-kicker">ACTIVE INCIDENT DISPATCH QUEUE</span>
            <h3>
              Pending Flood Warning Dispatches ({incidentList.length}{" "}
              {incidentList.length === 1 ? "Active Threat" : "Active Threats"})
            </h3>
            <p className="text-muted" style={{ margin: "4px 0 0", fontSize: "0.82rem" }}>
              Automated hydrological sensor triggers awaiting Civil Protection coordinator operational verification and community broadcast authorization. Warning directives can be customized prior to transmission.
            </p>
          </div>
        </div>

        <div className="alerts-container" style={{ padding: "18px 20px" }}>
          {incidentList.length === 0 ? (
            <div className="eoc-empty-state" style={{ padding: "48px 24px", textAlign: "center" }}>
              <div
                style={{
                  display: "inline-flex",
                  alignItems: "center",
                  justifyContent: "center",
                  width: "56px",
                  height: "56px",
                  borderRadius: "50%",
                  backgroundColor: "#ecfdf5",
                  marginBottom: "14px",
                }}
              >
                <ShieldCheck size={32} style={{ color: "#059669" }} />
              </div>
              <h3 style={{ margin: "0 0 6px", fontSize: "1.1rem", color: "var(--text-main)" }}>
                All Monitoring Stations Within Safe Limits
              </h3>
              <p className="text-muted" style={{ margin: 0, fontSize: "0.88rem", maxWidth: "520px", marginInline: "auto" }}>
                No critical hydrological flood threats detected. Sensor telemetry nodes are actively reporting baseline river conditions across Chadereka Ward 1. Early warning transmission gateways are on standby.
              </p>
            </div>
          ) : (
            <div className="incident-grid" style={{ display: "grid", gap: "18px" }}>
              {incidentList.map((group) => {
                const isProcessing = processingStation === group.deviceId;
                const totalReceivers = group.alerts[0]?.total_recipients || 1;

                const currentEn = getActiveEnglish(group);
                const currentSn = getActiveShona(group);
                const isEnEditing = !!editingMode[group.deviceId]?.en;
                const isSnEditing = !!editingMode[group.deviceId]?.sn;
                const isSaving = !!savingDirective[group.deviceId];
                const savedNotice = savedDirectiveNotice[group.deviceId];

                const enSmsSegments = Math.max(1, Math.ceil(currentEn.length / 160));
                const snSmsSegments = Math.max(1, Math.ceil(currentSn.length / 160));

                return (
                  <div
                    key={group.deviceId}
                    className={`incident-card ${
                      group.riskLevel === "high" ? "border-danger" : "border-warning"
                    }`}
                  >
                    {/* Incident Meta Header */}
                    <div
                      className="incident-header"
                      style={{
                        display: "flex",
                        justifyContent: "space-between",
                        alignItems: "center",
                        marginBottom: "14px",
                        flexWrap: "wrap",
                        gap: "10px",
                      }}
                    >
                      <div style={{ display: "flex", alignItems: "center", gap: "10px", flexWrap: "wrap" }}>
                        <span
                          className="node-pill"
                          style={{ display: "inline-flex", alignItems: "center", gap: "6px" }}
                        >
                          <Radio size={13} />
                          Station Node: <strong>{group.deviceId}</strong>
                        </span>
                        <StatusBadge type="risk" value={group.riskLevel} />
                        <span className="node-pill">
                          {group.alerts[0]?.attention_status === "acknowledged"
                            ? "Acknowledged · approval still required"
                            : group.alerts[0]?.attention_status === "escalated"
                              ? "Backup notified · approval still required"
                              : group.alerts[0]?.attention_status === "unrouted"
                                ? "No duty contact"
                                : "Awaiting acknowledgement"}
                        </span>
                        {canDecide && group.alerts[0]?.attention_status !== "acknowledged" ? (
                          <button
                            type="button"
                            className="btn btn-secondary btn-sm"
                            onClick={() => {
                              const id = group.alerts[0]?.id;
                              if (!token || !id) return;
                              void api.acknowledgeAlert(token, id).then(() => onRefresh());
                            }}
                          >
                            Acknowledge
                          </button>
                        ) : null}
                        <span className="broadcast-audience-pill">
                          <Users size={13} />
                          Audience: {totalReceivers.toLocaleString()} Registered{" "}
                          {totalReceivers === 1 ? "Recipient" : "Recipients"}
                        </span>
                      </div>
                      <span className="queued-time">
                        <Clock size={13} />
                        Logged: {formatDate(group.queuedAt)}
                      </span>
                    </div>

                    {/* Threat Assessment Callout Banner */}
                    <div
                      className={`incident-threat-callout ${
                        group.riskLevel === "high" ? "threat-high" : "threat-moderate"
                      }`}
                    >
                      <AlertTriangle size={18} style={{ flexShrink: 0, marginTop: "2px" }} />
                      <div style={{ flex: 1 }}>
                        <div
                          style={{
                            fontSize: "0.72rem",
                            fontWeight: 700,
                            letterSpacing: "0.06em",
                            textTransform: "uppercase",
                            marginBottom: "3px",
                          }}
                        >
                          Hydrological Threat Assessment
                        </div>
                        <div style={{ fontSize: "0.88rem", lineHeight: 1.45, fontWeight: 500 }}>
                          {group.explanation}
                        </div>
                      </div>
                    </div>

                    {/* Bilingual Emergency Dispatch Simulator with Message Update Capability */}
                    <div className="dispatch-simulator-grid">
                      {/* English Warning Card */}
                      <div className="dispatch-preview-card">
                        <div className="dispatch-preview-header">
                          <div style={{ display: "flex", alignItems: "center", gap: "6px", flexWrap: "wrap" }}>
                            <span
                              className="badge"
                              style={{
                                backgroundColor: "#e0f2fe",
                                color: "#0369a1",
                                fontSize: "0.7rem",
                                fontWeight: 700,
                                padding: "2px 6px",
                              }}
                            >
                              EN
                            </span>
                            <span style={{ color: "var(--text-main)", fontWeight: 600 }}>
                              English Warning Directive
                            </span>
                            {isCustomizedEnglish(group) && (
                              <span className="customized-tag" title="Message modified from system default">
                                <Edit3 size={10} /> Customized
                              </span>
                            )}
                          </div>

                          <div style={{ display: "flex", alignItems: "center", gap: "8px", flexWrap: "wrap" }}>
                            <span
                              style={{
                                display: "inline-flex",
                                alignItems: "center",
                                gap: "3px",
                                fontSize: "0.72rem",
                                color: "var(--text-muted)",
                              }}
                            >
                              <MessageSquare size={12} /> SMS & WhatsApp • {currentEn.length} chars ({enSmsSegments} SMS)
                            </span>

                            {canDecide && !isEnEditing && (
                              <button
                                type="button"
                                className="btn btn-secondary btn-xs"
                                onClick={() => startEditing(group.deviceId, "en", currentEn)}
                                title="Edit English emergency warning message"
                              >
                                <Edit3 size={12} />
                                <span>Edit Message</span>
                              </button>
                            )}

                            {canDecide && isEnEditing && (
                              <div style={{ display: "flex", gap: "4px" }}>
                                <button
                                  type="button"
                                  className="btn btn-secondary btn-xs"
                                  onClick={() => resetToDefault(group, "en")}
                                  title="Reset to automated hydrological warning text"
                                >
                                  <RotateCcw size={11} />
                                  <span>Reset</span>
                                </button>
                                <button
                                  type="button"
                                  className="btn btn-primary btn-xs"
                                  disabled={isSaving}
                                  onClick={() => saveDirective(group, "en")}
                                  title="Save custom directive to database"
                                >
                                  <Save size={11} />
                                  <span>{isSaving ? "Saving..." : "Save"}</span>
                                </button>
                              </div>
                            )}
                          </div>
                        </div>

                        <div className="dispatch-preview-body" style={{ borderLeft: "3px solid #0284c7" }}>
                          {isEnEditing ? (
                            <div>
                              <textarea
                                className="dispatch-textarea"
                                rows={4}
                                value={currentEn}
                                onChange={(e) =>
                                  setEditedEnglish((prev) => ({
                                    ...prev,
                                    [group.deviceId]: e.target.value,
                                  }))
                                }
                                placeholder="Enter custom English emergency directive..."
                              />
                              <div
                                style={{
                                  display: "flex",
                                  justifyContent: "space-between",
                                  alignItems: "center",
                                  marginTop: "6px",
                                  fontSize: "0.74rem",
                                  color: "var(--text-muted)",
                                }}
                              >
                                <span>
                                  💡 Add local guidance: safe assembly points (e.g. Chadereka Clinic), impassable bridges, or evacuation directions.
                                </span>
                                <span style={{ fontWeight: 600 }}>
                                  {currentEn.length} chars
                                </span>
                              </div>
                            </div>
                          ) : (
                            <p style={{ margin: 0, color: "#0f172a" }}>{currentEn}</p>
                          )}
                        </div>
                      </div>

                      {/* ChiShona Warning Card */}
                      <div className="dispatch-preview-card">
                        <div className="dispatch-preview-header">
                          <div style={{ display: "flex", alignItems: "center", gap: "6px", flexWrap: "wrap" }}>
                            <span
                              className="badge"
                              style={{
                                backgroundColor: "#fef3c7",
                                color: "#b45309",
                                fontSize: "0.7rem",
                                fontWeight: 700,
                                padding: "2px 6px",
                              }}
                            >
                              SN
                            </span>
                            <span style={{ color: "var(--text-main)", fontWeight: 600 }}>
                              Mashoko eYambiro yeChiShona
                            </span>
                            {isCustomizedShona(group) && (
                              <span className="customized-tag" title="Mashoko akagadziridzwa">
                                <Edit3 size={10} /> Customized
                              </span>
                            )}
                          </div>

                          <div style={{ display: "flex", alignItems: "center", gap: "8px", flexWrap: "wrap" }}>
                            <span
                              style={{
                                display: "inline-flex",
                                alignItems: "center",
                                gap: "3px",
                                fontSize: "0.72rem",
                                color: "var(--text-muted)",
                              }}
                            >
                              <MessageSquare size={12} /> SMS & WhatsApp • {currentSn.length} chars ({snSmsSegments} SMS)
                            </span>

                            {canDecide && !isSnEditing && (
                              <button
                                type="button"
                                className="btn btn-secondary btn-xs"
                                onClick={() => startEditing(group.deviceId, "sn", currentSn)}
                                title="Gadziridza mashoko eyambiro yeChiShona"
                              >
                                <Edit3 size={12} />
                                <span>Edit Message</span>
                              </button>
                            )}

                            {canDecide && isSnEditing && (
                              <div style={{ display: "flex", gap: "4px" }}>
                                <button
                                  type="button"
                                  className="btn btn-secondary btn-xs"
                                  onClick={() => resetToDefault(group, "sn")}
                                  title="Dzoserai mashoko akanyorwa nehurongwa"
                                >
                                  <RotateCcw size={11} />
                                  <span>Reset</span>
                                </button>
                                <button
                                  type="button"
                                  className="btn btn-primary btn-xs"
                                  disabled={isSaving}
                                  onClick={() => saveDirective(group, "sn")}
                                  title="Chengetedzai mashoko aya"
                                >
                                  <Save size={11} />
                                  <span>{isSaving ? "Saving..." : "Save"}</span>
                                </button>
                              </div>
                            )}
                          </div>
                        </div>

                        <div className="dispatch-preview-body" style={{ borderLeft: "3px solid #d97706" }}>
                          {isSnEditing ? (
                            <div>
                              <textarea
                                className="dispatch-textarea"
                                rows={4}
                                value={currentSn}
                                onChange={(e) =>
                                  setEditedShona((prev) => ({
                                    ...prev,
                                    [group.deviceId]: e.target.value,
                                  }))
                                }
                                placeholder="Nyora mashoko eyambiro akagadziridzwa muChiShona..."
                              />
                              <div
                                style={{
                                  display: "flex",
                                  justifyContent: "space-between",
                                  alignItems: "center",
                                  marginTop: "6px",
                                  fontSize: "0.74rem",
                                  color: "var(--text-muted)",
                                }}
                              >
                                <span>
                                  💡 Zano: Munokwanisa kutaura nzvimbo dzakachengeteka dzekutamira (sepa Dambakurima School kana Kiriniki).
                                </span>
                                <span style={{ fontWeight: 600 }}>
                                  {currentSn.length} chars
                                </span>
                              </div>
                            </div>
                          ) : (
                            <p style={{ margin: 0, color: "#0f172a" }}>{currentSn}</p>
                          )}
                        </div>
                      </div>
                    </div>

                    {/* Saved Directive Banner Notice */}
                    {savedNotice && (
                      <div
                        style={{
                          display: "inline-flex",
                          alignItems: "center",
                          gap: "6px",
                          backgroundColor: "#f0fdf4",
                          border: "1px solid #bbf7d0",
                          color: "#15803d",
                          fontSize: "0.8rem",
                          fontWeight: 600,
                          padding: "6px 12px",
                          borderRadius: "6px",
                          marginBottom: "14px",
                        }}
                      >
                        <Check size={14} />
                        <span>{savedNotice}</span>
                      </div>
                    )}

                    {/* Operational Authorization & Verification Controls */}
                    {canDecide ? (
                      <div
                        className="approval-action-row"
                        style={{ flexDirection: "column", alignItems: "stretch", gap: "10px" }}
                      >
                        <div>
                          <label
                            htmlFor={`reason-${group.deviceId}`}
                            style={{
                              display: "block",
                              fontSize: "0.8rem",
                              fontWeight: 600,
                              color: "var(--text-main)",
                              marginBottom: "4px",
                            }}
                          >
                            Operational Justification & Verification Notes (Mandatory for Audit Trail):
                          </label>
                          <input
                            id={`reason-${group.deviceId}`}
                            type="text"
                            className="form-input"
                            style={{ width: "100%", padding: "8px 12px", fontSize: "0.85rem" }}
                            placeholder="e.g., Hydrological sensor telemetry cross-referenced; river stage exceeded 3.2m warning threshold at Chadereka bridge."
                            value={approvalReasons[group.deviceId] || ""}
                            onChange={(e) =>
                              setApprovalReasons((prev) => ({
                                ...prev,
                                [group.deviceId]: e.target.value,
                              }))
                            }
                          />
                          <span
                            style={{
                              display: "block",
                              fontSize: "0.74rem",
                              color: "var(--text-muted)",
                              marginTop: "4px",
                            }}
                          >
                            Record verification source before dispatching (e.g., physical river gauge confirmation, sensor cross-validation, or upstream observer report).
                          </span>
                        </div>

                        <div style={{ display: "flex", gap: "10px", marginTop: "6px", flexWrap: "wrap" }}>
                          <button
                            type="button"
                            className="btn btn-primary btn-sm"
                            disabled={isProcessing}
                            onClick={() => handleBroadcast(group, "approve")}
                            style={{
                              display: "inline-flex",
                              alignItems: "center",
                              gap: "6px",
                              padding: "8px 16px",
                              fontWeight: 600,
                            }}
                          >
                            <Send size={14} className={isProcessing ? "spin" : ""} />
                            <span>
                              {isProcessing
                                ? "Authorizing & Transmitting Dispatches..."
                                : `Authorize & Dispatch Broadcast (${totalReceivers.toLocaleString()} ${
                                    totalReceivers === 1 ? "Recipient" : "Recipients"
                                  })`}
                            </span>
                          </button>
                          <button
                            type="button"
                            className="btn btn-danger btn-sm"
                            disabled={isProcessing}
                            onClick={() => handleBroadcast(group, "reject")}
                            style={{
                              display: "inline-flex",
                              alignItems: "center",
                              gap: "6px",
                              padding: "8px 14px",
                            }}
                          >
                            <XCircle size={14} />
                            <span>Dismiss & Log False Alarm</span>
                          </button>
                        </div>
                      </div>
                    ) : (
                      <div
                        style={{
                          display: "flex",
                          alignItems: "center",
                          gap: "8px",
                          padding: "10px 14px",
                          backgroundColor: "#f8fafc",
                          borderRadius: "6px",
                          border: "1px solid #e2e8f0",
                          fontSize: "0.82rem",
                          color: "var(--text-muted)",
                        }}
                      >
                        <AlertCircle size={15} />
                        <span>
                          Read-Only Operator Mode: Civil Protection Coordinator authorization is required to edit warning directives and approve emergency broadcasts.
                        </span>
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          )}
        </div>
      </div>

      {/* Section 2: Historical Warning Broadcasts & Incident Archive */}
      <div className="eoc-panel">
        <div className="eoc-panel-header">
          <div>
            <span className="panel-kicker">HISTORICAL TRANSMISSION AUDIT TRAIL</span>
            <h3>
              Emergency Broadcast Archive & Delivery Records ({historicalAlerts.length.toLocaleString()})
            </h3>
            <p className="text-muted" style={{ margin: "4px 0 0", fontSize: "0.82rem" }}>
              Comprehensive operational audit trail of all civil protection flood warnings authorized and transmitted across Chadereka Ward 1. Select any broadcast record to audit recipient delivery receipts or re-dispatch failed channels.
            </p>
          </div>
        </div>

        {historicalAlerts.length === 0 ? (
          <p className="text-muted" style={{ padding: "24px 20px", margin: 0 }}>
            No historical broadcast records on file. Approved dispatches and stood-down alerts will be archived here.
          </p>
        ) : (
          <div className="table-responsive">
            <table className="eoc-table">
              <thead>
                <tr>
                  <th>INCIDENT ID</th>
                  <th>MONITORING STATION</th>
                  <th>SEVERITY LEVEL</th>
                  <th>TARGET AUDIENCE</th>
                  <th>GATEWAY STATUS</th>
                  <th>DISPATCH STATE</th>
                  <th>DISPATCH TIMESTAMP</th>
                  <th>OPERATIONAL JUSTIFICATION</th>
                  <th style={{ textAlign: "right" }}>TRANSMISSION AUDIT</th>
                </tr>
              </thead>
              <tbody>
                {paginatedHistoricalAlerts.map((alert) => {
                  const total =
                    alert.total_recipients ||
                    (alert.succeeded_count || 0) + (alert.failed_count || 0) ||
                    1;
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
                        <span style={{ display: "inline-flex", alignItems: "center", gap: "5px" }}>
                          <Radio size={12} className="text-muted" />
                          <code style={{ fontSize: "0.82rem", fontWeight: 600 }}>{alert.device_id}</code>
                        </span>
                      </td>
                      <td>
                        <StatusBadge type="risk" value={alert.risk_level} size="sm" />
                      </td>
                      <td>
                        <span style={{ fontSize: "0.85rem", fontWeight: 600 }}>
                          {total.toLocaleString()} {total === 1 ? "recipient" : "recipients"}
                        </span>
                      </td>
                      <td>
                        <div style={{ display: "inline-flex", gap: "6px", alignItems: "center" }}>
                          {succeeded > 0 && (
                            <span
                              className="badge"
                              style={{ backgroundColor: "#dcfce7", color: "#15803d", fontSize: "0.75rem", fontWeight: 600 }}
                            >
                              ✓ {succeeded.toLocaleString()} Delivered
                            </span>
                          )}
                          {failed > 0 && (
                            <span
                              className="badge"
                              style={{ backgroundColor: "#fee2e2", color: "#b91c1c", fontSize: "0.75rem", fontWeight: 600 }}
                            >
                              ✗ {failed.toLocaleString()} Undelivered
                            </span>
                          )}
                          {succeeded === 0 && failed === 0 && (
                            <span className="badge badge-muted">Pending Transmission</span>
                          )}
                        </div>
                      </td>
                      <td>
                        <StatusBadge type="alert" value={alert.status} size="sm" />
                      </td>
                      <td className="time-cell" style={{ fontSize: "0.78rem" }}>
                        {formatDate(alert.sent_at || alert.approved_at || alert.created_at)}
                      </td>
                      <td
                        style={{
                          fontSize: "0.8rem",
                          maxWidth: "260px",
                          overflow: "hidden",
                          textOverflow: "ellipsis",
                          whiteSpace: "nowrap",
                        }}
                      >
                        {alert.approval_reason || "—"}
                      </td>
                      <td style={{ textAlign: "right" }}>
                        <button
                          type="button"
                          className="btn btn-secondary btn-sm"
                          style={{ padding: "4px 10px", fontSize: "0.75rem" }}
                          onClick={(e) => {
                            e.stopPropagation();
                            handleOpenDeliveries(alert);
                          }}
                        >
                          <span>Audit Deliveries</span>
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

        {historicalAlerts.length > 0 && (
          <Pagination
            currentPage={auditPage}
            totalItems={historicalAlerts.length}
            pageSize={auditPageSize}
            onPageChange={setAuditPage}
            onPageSizeChange={setAuditPageSize}
            pageSizeOptions={[10, 25, 50]}
            itemLabel="incident broadcasts"
          />
        )}
      </div>

      {/* MODAL: INSPECT INDIVIDUAL RECIPIENT TRANSMISSIONS FOR ONE ALERT */}
      {selectedAlert && (
        <div
          style={{
            position: "fixed",
            top: 0,
            left: 0,
            right: 0,
            bottom: 0,
            backgroundColor: "rgba(15, 23, 42, 0.65)",
            backdropFilter: "blur(2px)",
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
              maxWidth: "920px",
              maxHeight: "90vh",
              overflowY: "auto",
              padding: "24px 28px",
              boxShadow: "0 25px 50px -12px rgba(0, 0, 0, 0.35)",
            }}
            onClick={(e) => e.stopPropagation()}
          >
            {/* Modal Header */}
            <div
              style={{
                display: "flex",
                justifyContent: "space-between",
                alignItems: "flex-start",
                marginBottom: "18px",
                paddingBottom: "14px",
                borderBottom: "1px solid var(--border-color)",
              }}
            >
              <div>
                <div style={{ display: "flex", alignItems: "center", gap: "8px", marginBottom: "6px", flexWrap: "wrap" }}>
                  <h3 style={{ margin: 0, fontSize: "1.25rem", color: "var(--text-main)" }}>
                    Incident #{selectedAlert.id} • Emergency Broadcast Transmission Audit
                  </h3>
                  <StatusBadge type="risk" value={selectedAlert.risk_level} size="sm" />
                  <span
                    className="node-pill"
                    style={{ fontSize: "0.78rem", display: "inline-flex", alignItems: "center", gap: "4px" }}
                  >
                    <Radio size={12} />
                    Station: {selectedAlert.device_id}
                  </span>
                </div>
                <p style={{ margin: 0, fontSize: "0.82rem", color: "var(--text-muted)" }}>
                  Authorized dispatch timestamp: {formatDate(selectedAlert.sent_at || selectedAlert.approved_at)}.
                  Operational justification: "{selectedAlert.approval_reason || "Hydrological flood threshold exceeded."}"
                </p>
              </div>
              <button
                type="button"
                onClick={() => setSelectedAlert(null)}
                style={{
                  background: "none",
                  border: "none",
                  cursor: "pointer",
                  padding: "6px",
                  borderRadius: "6px",
                  color: "var(--text-muted)",
                }}
                title="Close Audit"
              >
                <X size={20} />
              </button>
            </div>

            {/* Delivery KPI Summary Bar */}
            <div
              style={{
                display: "grid",
                gridTemplateColumns: "repeat(auto-fit, minmax(200px, 1fr))",
                gap: "12px",
                marginBottom: "18px",
              }}
            >
              <div
                className="eoc-card"
                style={{
                  padding: "14px 18px",
                  backgroundColor: "#f8fafc",
                  borderRadius: "8px",
                  border: "1px solid #e2e8f0",
                }}
              >
                <span
                  style={{
                    fontSize: "0.72rem",
                    color: "var(--text-muted)",
                    fontWeight: 700,
                    textTransform: "uppercase",
                    letterSpacing: "0.05em",
                  }}
                >
                  TOTAL TARGET AUDIENCE
                </span>
                <div style={{ fontSize: "1.4rem", fontWeight: 800, marginTop: "2px" }}>
                  {(deliveries.length > 0 ? deliveries.length : selectedAlert.total_recipients || 1).toLocaleString()}
                </div>
                <span style={{ fontSize: "0.74rem", color: "var(--text-muted)" }}>
                  Registered Community Subscribers
                </span>
              </div>

              <div
                className="eoc-card"
                style={{
                  padding: "14px 18px",
                  backgroundColor: "#f0fdf4",
                  borderRadius: "8px",
                  border: "1px solid #bbf7d0",
                }}
              >
                <span
                  style={{
                    fontSize: "0.72rem",
                    color: "#15803d",
                    fontWeight: 700,
                    textTransform: "uppercase",
                    letterSpacing: "0.05em",
                  }}
                >
                  SUCCESSFULLY DELIVERED
                </span>
                <div style={{ fontSize: "1.4rem", fontWeight: 800, color: "#15803d", marginTop: "2px" }}>
                  {(succeededCount > 0
                    ? succeededCount
                    : selectedAlert.succeeded_count || (selectedAlert.status === "sent" ? 1 : 0)
                  ).toLocaleString()}
                </div>
                <span style={{ fontSize: "0.74rem", color: "#166534" }}>
                  Confirmed Gateway Transmissions
                </span>
              </div>

              <div
                className="eoc-card"
                style={{
                  padding: "14px 18px",
                  backgroundColor: failedCount > 0 ? "#fef2f2" : "#f8fafc",
                  borderRadius: "8px",
                  border: failedCount > 0 ? "1px solid #fecaca" : "1px solid #e2e8f0",
                }}
              >
                <span
                  style={{
                    fontSize: "0.72rem",
                    color: failedCount > 0 ? "#b91c1c" : "var(--text-muted)",
                    fontWeight: 700,
                    textTransform: "uppercase",
                    letterSpacing: "0.05em",
                  }}
                >
                  DELIVERY FAILURES
                </span>
                <div
                  style={{
                    fontSize: "1.4rem",
                    fontWeight: 800,
                    color: failedCount > 0 ? "#b91c1c" : "inherit",
                    marginTop: "2px",
                  }}
                >
                  {failedCount.toLocaleString()}
                </div>
                <span style={{ fontSize: "0.74rem", color: failedCount > 0 ? "#991b1b" : "var(--text-muted)" }}>
                  {failedCount === 0 ? "Zero Gateway Failures" : "Undelivered Dispatches"}
                </span>
              </div>
            </div>

            {retryNotice && (
              <div className={`eoc-banner banner-${retryNotice.type}`} style={{ marginBottom: "14px" }}>
                {retryNotice.type === "success" ? <CheckCircle2 size={16} /> : <AlertCircle size={16} />}
                <div className="banner-content">{retryNotice.text}</div>
              </div>
            )}

            {/* Filters, Search, and Re-dispatch Actions */}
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
                  All Transmissions ({deliveries.length})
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

              {/* Search and Re-dispatch Controls */}
              <div style={{ display: "flex", gap: "8px", alignItems: "center" }}>
                <div className="search-box" style={{ maxWidth: "260px" }}>
                  <Search size={14} className="search-icon" />
                  <input
                    type="text"
                    className="search-input"
                    placeholder="Search name or phone (+263)..."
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
                    title="Re-dispatch only to failed community recipients"
                    style={{ display: "inline-flex", alignItems: "center", gap: "6px" }}
                  >
                    <RotateCcw size={14} className={retrying ? "spin" : ""} />
                    <span>
                      {retrying
                        ? "Re-dispatching..."
                        : `Re-dispatch ${failedCount} Failed ${failedCount === 1 ? "Recipient" : "Recipients"}`}
                    </span>
                  </button>
                )}
              </div>
            </div>

            {/* Deliveries Table */}
            {loadingDeliveries ? (
              <div style={{ textAlign: "center", padding: "44px 0", color: "var(--text-muted)" }}>
                <RefreshCw size={26} className="spin" style={{ marginBottom: "10px" }} />
                <div style={{ fontSize: "0.9rem", fontWeight: 500 }}>
                  Retrieving transmission audit records from communication gateways...
                </div>
              </div>
            ) : filteredDeliveries.length === 0 ? (
              <div
                style={{
                  textAlign: "center",
                  padding: "40px 20px",
                  backgroundColor: "#f8fafc",
                  borderRadius: "8px",
                  border: "1px dashed #cbd5e1",
                }}
              >
                <ShieldCheck size={36} className="text-muted" style={{ marginBottom: "10px", color: "#10b981" }} />
                <h4 style={{ margin: "0 0 4px", fontSize: "1rem", color: "var(--text-main)" }}>
                  {deliveryFilter === "failed"
                    ? "100% Transmission Success Rate"
                    : deliveryFilter === "sent"
                    ? "No Delivered Records Found"
                    : "No Delivery Records on File"}
                </h4>
                <p style={{ margin: 0, fontSize: "0.82rem", color: "var(--text-muted)", maxWidth: "460px", marginInline: "auto" }}>
                  {deliveryFilter === "failed"
                    ? "All registered community recipients successfully received this emergency alert via SMS and WhatsApp gateways."
                    : "Individual recipient transmissions will appear here once the warning broadcast is dispatched."}
                </p>
              </div>
            ) : (
              <div className="table-responsive" style={{ maxHeight: "420px", overflowY: "auto" }}>
                <table className="eoc-table">
                  <thead>
                    <tr>
                      <th>COMMUNITY RECIPIENT</th>
                      {canViewPhones ? <th>PHONE NUMBER</th> : null}
                      <th>DISPATCH CHANNEL</th>
                      <th>LANGUAGE</th>
                      <th>GATEWAY STATUS</th>
                      <th>GATEWAY RECEIPT / ERROR LOG</th>
                      <th>TRANSMISSION TIMESTAMP</th>
                    </tr>
                  </thead>
                  <tbody>
                    {paginatedDeliveries.map((d) => {
                      const isSuccess = d.status === "sent";

                      return (
                        <tr key={d.id}>
                          <td>
                            <strong style={{ fontSize: "0.85rem", display: "block" }}>
                              {d.recipient_name || "Community Member"}
                            </strong>
                          </td>
                          {canViewPhones ? (
                            <td>
                              <code style={{ fontSize: "0.82rem", fontWeight: 600 }}>{d.recipient_phone}</code>
                            </td>
                          ) : null}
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
                              {d.language === "sn" ? "ChiShona" : "English"}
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
                                  color: "#15803d",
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
                                  color: "#b91c1c",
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
                              <span style={{ color: "#b91c1c" }}>
                                {d.error_message || "Network / Gateway Failure"}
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

            {filteredDeliveries.length > 0 && (
              <Pagination
                currentPage={deliveryPage}
                totalItems={filteredDeliveries.length}
                pageSize={deliveryPageSize}
                onPageChange={setDeliveryPage}
                onPageSizeChange={setDeliveryPageSize}
                pageSizeOptions={[25, 50, 100, 250]}
                itemLabel="deliveries"
              />
            )}

            <div style={{ marginTop: "18px", display: "flex", justifyContent: "flex-end" }}>
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                onClick={() => setSelectedAlert(null)}
              >
                Close Audit View
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
