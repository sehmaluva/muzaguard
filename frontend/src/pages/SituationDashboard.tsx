import React, { useEffect, useState } from "react";
import {
  AlertCircle,
  AlertTriangle,
  ArrowRight,
  BookOpen,
  CheckCircle2,
  Cpu,
  Layers,
  RefreshCw,
  TrendingUp,
  Waves,
} from "lucide-react";
import { HydroChart } from "../components/charts/HydroChart";
import { StatusBadge } from "../components/StatusBadge";
import { api } from "../services/api";
import { AlertRecord, Reading, ReviewPacket } from "../types";

interface SituationDashboardProps {
  token: string;
  deviceId: string;
  onDeviceChange: (id: string) => void;
  review: ReviewPacket | null;
  readings: Reading[];
  alerts: AlertRecord[];
  canDecide: boolean;
  onRefresh: () => Promise<void>;
  onQueueAlert: () => Promise<string>;
  onNavigateToHydrology: () => void;
  onNavigateToForecast: () => void;
  onNavigateToIks: () => void;
  onNavigateToAlerts: () => void;
}

export const SituationDashboard: React.FC<SituationDashboardProps> = ({
  token,
  deviceId,
  onDeviceChange,
  review,
  readings,
  alerts,
  canDecide,
  onRefresh,
  onQueueAlert,
  onNavigateToHydrology,
  onNavigateToForecast,
  onNavigateToIks,
  onNavigateToAlerts,
}) => {
  const [isRefreshing, setIsRefreshing] = useState(false);
  const [isQueueing, setIsQueueing] = useState(false);
  const [actionMessage, setActionMessage] = useState<string | null>(null);
  const [series, setSeries] = useState<Reading[]>([]);

  useEffect(() => {
    let cancelled = false;
    api
      .readingsHistory(token, deviceId, 240)
      .then((page) => {
        if (!cancelled) setSeries([...(page.results || [])].reverse());
      })
      .catch(() => {
        if (!cancelled) setSeries([]);
      });
    return () => {
      cancelled = true;
    };
  }, [token, deviceId, readings]);

  const pendingAlerts = alerts.filter((a) => a.status === "pending");
  const latestReading = readings.find((r) => r.device_id === deviceId) ?? readings[0];

  const handleRefresh = async () => {
    setIsRefreshing(true);
    setActionMessage(null);
    try {
      await onRefresh();
    } finally {
      setIsRefreshing(false);
    }
  };

  const handleQueue = async () => {
    if (!canDecide) return;
    setIsQueueing(true);
    setActionMessage(null);
    try {
      const msg = await onQueueAlert();
      setActionMessage(msg);
    } catch (err) {
      setActionMessage(err instanceof Error ? err.message : "Failed to queue alert.");
    } finally {
      setIsQueueing(false);
    }
  };

  const riskLevel = review?.gated_decision.risk_level ?? "low";
  const model = review?.lightgbm ?? null;

  return (
    <div className="eoc-page">
      {/* Header */}
      <header className="eoc-page-header">
        <div>
          <span className="eoc-eyebrow">CHADEREKA WARD 1 · OPERATIONS CENTER</span>
          <h1 className="eoc-page-title">Situation Overview</h1>
        </div>
        <div className="eoc-header-controls">
          <div className="station-selector-wrap">
            <label htmlFor="station-select">Node:</label>
            <input
              id="station-select"
              type="text"
              value={deviceId}
              onChange={(e) => onDeviceChange(e.target.value)}
              className="eoc-input station-input"
            />
          </div>
          <button
            type="button"
            className="btn btn-secondary"
            onClick={handleRefresh}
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

      {actionMessage ? (
        <div className="eoc-banner banner-info" role="status">
          <CheckCircle2 size={18} />
          <span>{actionMessage}</span>
        </div>
      ) : null}

      {/* Pending Warning Banner if alerts are waiting */}
      {pendingAlerts.length > 0 ? (
        <div className="eoc-banner banner-warning">
          <div className="banner-content">
            <AlertCircle size={20} className="banner-icon" />
            <div>
              <strong>{pendingAlerts.length} Flood Warning SMS Awaiting Approval</strong>
              <p>Review and authorize outbound SMS notifications before dispatching to community coordinators.</p>
            </div>
          </div>
          <button
            type="button"
            className="btn btn-dark btn-sm"
            onClick={onNavigateToAlerts}
          >
            <span>Review Queue</span>
            <ArrowRight size={14} />
          </button>
        </div>
      ) : null}

      {/* Clean High-Level Threat Status */}
      <div className={`eoc-threat-banner threat-${riskLevel || "low"}`} style={{ marginBottom: "20px" }}>
        <div className="threat-left">
          <span className="threat-label">OVERALL WARD FLOOD THREAT</span>
          <div className="threat-status-row">
            <StatusBadge type="risk" value={riskLevel} />
            <span className="threat-confidence">
              Status: {review?.gated_decision.status.replace(/_/g, " ").toUpperCase() || "MONITORING"}
            </span>
          </div>
          <p className="threat-explanation">
            {review?.gated_decision.explanation || "System telemetry within expected bounds."}
          </p>
        </div>

        {model ? (
          <div className="threat-right">
            <span className="model-prob-label">ML Forecast Probability</span>
            <span className="model-prob-value">{(model.probability * 100).toFixed(0)}%</span>
            <span className="model-prob-sub">Risk category: {model.risk_level.toUpperCase()}</span>
          </div>
        ) : null}
      </div>

      {/* 4 Clean Metric Stat Cards */}
      <div className="eoc-panel chart-panel situation-chart">
        <div className="eoc-panel-header">
          <div>
            <span className="panel-kicker">LIVE RIVER PROFILE</span>
            <h3>Recent water level</h3>
          </div>
          <button type="button" className="btn btn-secondary btn-sm" onClick={onNavigateToHydrology}>
            <span>Full history</span>
            <ArrowRight size={14} />
          </button>
        </div>
        <div className="chart-shell">
          <HydroChart readings={series.length ? series : review?.readings ?? []} />
        </div>
      </div>

      <div className="eoc-metrics-grid metrics-quad">
        <div className="metric-card">
          <div className="metric-header">
            <span className="metric-title">WATER LEVEL</span>
            <Waves size={16} className="metric-icon" />
          </div>
          <div className="metric-body">
            <span className="metric-big-num">
              {latestReading?.water_level_cm != null ? latestReading.water_level_cm : "—"}
            </span>
            <span className="metric-unit">cm</span>
          </div>
          <div className="metric-footer">
            <span className="metric-muted">Threshold: 180cm danger</span>
          </div>
        </div>

        <div className="metric-card">
          <div className="metric-header">
            <span className="metric-title">24H PRECIPITATION</span>
            <TrendingUp size={16} className="metric-icon" />
          </div>
          <div className="metric-body">
            <span className="metric-big-num">
              {latestReading?.rainfall_mm != null ? latestReading.rainfall_mm : "—"}
            </span>
            <span className="metric-unit">mm</span>
          </div>
          <div className="metric-footer">
            <span className="metric-muted">Rain gauge Chadereka</span>
          </div>
        </div>

        <div className="metric-card">
          <div className="metric-header">
            <span className="metric-title">SOIL SATURATION</span>
            <Layers size={16} className="metric-icon" />
          </div>
          <div className="metric-body">
            <span className="metric-big-num">
              {latestReading?.soil_moisture_pct != null ? latestReading.soil_moisture_pct : "—"}
            </span>
            <span className="metric-unit">%</span>
          </div>
          <div className="metric-footer">
            <span className="metric-muted">Basin moisture index</span>
          </div>
        </div>

        <div className="metric-card">
          <div className="metric-header">
            <span className="metric-title">IKS SIGNALS</span>
            <BookOpen size={16} className="metric-icon" />
          </div>
          <div className="metric-body">
            <span className="metric-big-num">
              {review?.iks_corroboration.report_count ?? 0}
            </span>
            <span className="metric-unit">reports</span>
          </div>
          <div className="metric-footer">
            <span className={`badge badge-${review?.iks_corroboration.priority === "raised" ? "risk-high" : "muted"} badge-sm`}>
              IKS {review?.iks_corroboration.priority.toUpperCase() || "NONE"}
            </span>
          </div>
        </div>
      </div>

      {/* Clean Operations Modules Nav Cards (2x2 Grid) */}
      <div className="eoc-section-title" style={{ fontSize: "0.82rem", fontWeight: 700, color: "var(--text-muted)", letterSpacing: "0.06em", marginBottom: "12px" }}>
        DETAILED OPERATIONAL VIEWS
      </div>

      <div className="overview-cards-grid">
        {/* Card 1: Water Level Analytics */}
        <div className="overview-module-card" onClick={onNavigateToHydrology}>
          <div className="module-card-icon">
            <Waves size={24} />
          </div>
          <div className="module-card-content">
            <h3>Water Level Analytics & History</h3>
            <p>
              Dedicated full-page time-series graphs, zoom in/out controls (1h, 24h, 7d, 30d, all history), threshold lines, and telemetry CSV export.
            </p>
            <span className="module-action-link">
              <span>Open Water Level Graphs</span>
              <ArrowRight size={14} />
            </span>
          </div>
        </div>

        {/* Card 2: Predictive ML Models */}
        <div className="overview-module-card" onClick={onNavigateToForecast}>
          <div className="module-card-icon">
            <Cpu size={24} />
          </div>
          <div className="module-card-content">
            <h3>Predictive Models & Forecast</h3>
            <p>
              LightGBM flood prediction probability, SHAP feature importance breakdown (water level, rainfall, soil), and baseline comparisons.
            </p>
            <span className="module-action-link">
              <span>View Predictive Models</span>
              <ArrowRight size={14} />
            </span>
          </div>
        </div>

        {/* Card 3: Indigenous Knowledge (IKS) */}
        <div className="overview-module-card" onClick={onNavigateToIks}>
          <div className="module-card-icon">
            <BookOpen size={24} />
          </div>
          <div className="module-card-content">
            <h3>Indigenous Knowledge Systems (IKS)</h3>
            <p>
              Multi-modal community reports explorer (field photos, voice audio notes, WhatsApp, USSD), focal intake form, and indicators catalog.
            </p>
            <span className="module-action-link">
              <span>Explore Community Reports</span>
              <ArrowRight size={14} />
            </span>
          </div>
        </div>

        {/* Card 4: Early Warnings & SMS */}
        <div className="overview-module-card" onClick={onNavigateToAlerts}>
          <div className="module-card-icon">
            <AlertTriangle size={24} />
          </div>
          <div className="module-card-content">
            <h3>Early Warnings & SMS Dispatch</h3>
            <p>
              Human-in-the-loop warning queue, Shona and English SMS previews, operational justification requirements, and Twilio SMS audit logs.
            </p>
            <span className="module-action-link">
              <span>Manage Warnings Queue</span>
              <ArrowRight size={14} />
            </span>
          </div>
        </div>
      </div>
    </div>
  );
};
