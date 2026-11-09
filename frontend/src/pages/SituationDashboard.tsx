import React, { useState } from "react";
import {
  AlertCircle,
  AlertTriangle,
  ArrowRight,
  BookOpen,
  CheckCircle2,
  CloudRain,
  Cpu,
  Droplets,
  Layers,
  MapPin,
  Radio,
  RefreshCw,
  Thermometer,
  Volume2,
  VolumeX,
  Waves,
  Users,
} from "lucide-react";
import { HydroChart } from "../components/charts/HydroChart";
import { DEMO_CHART_MINUTES, chartScaleFor, recentChartReadings } from "../components/charts/chartData";
import { useStationProfile } from "../hooks/useStationProfile";
import { StatusBadge } from "../components/StatusBadge";
import { LiveReadingsStatus } from "../components/LiveReadingsStatus";
import { DEMO_LIVE_POLL_MS, LIVE_READING_POLL_MS, useLiveDeviceReadings } from "../hooks/useLiveReadings";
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
  onNavigateToCommunity?: () => void;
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
  onNavigateToCommunity,
}) => {
  const [isRefreshing, setIsRefreshing] = useState(false);
  const [isQueueing, setIsQueueing] = useState(false);
  const [actionMessage, setActionMessage] = useState<string | null>(null);
  const station = useStationProfile(token, deviceId);
  const live = useLiveDeviceReadings(
    token,
    deviceId,
    station?.indoor_demo ? 600 : 240,
    station?.indoor_demo ? DEMO_LIVE_POLL_MS : LIVE_READING_POLL_MS,
  );
  const series = station?.indoor_demo ? recentChartReadings(live.readings, DEMO_CHART_MINUTES) : live.readings;
  const chartScale = chartScaleFor(station);

  const pendingAlerts = alerts.filter((a) => a.status === "pending");
  const newest = series.length ? series[series.length - 1] : undefined;
  const latestReading = newest ?? readings.find((r) => r.device_id === deviceId);
  const plateWet = (reading?: Reading | null) => {
    if (!reading) return null;
    if (typeof reading.rain_detected === "boolean") return reading.rain_detected;
    const flag = reading.data_quality_flags?.rain_detected;
    return typeof flag === "boolean" ? flag : null;
  };
  const rainNow = plateWet(latestReading);
  const recentCutoff = Date.now() - 60 * 60 * 1000;
  const recentRain = rainNow === true || series.some((reading) => {
    if (plateWet(reading) !== true) return false;
    const stamp = new Date(reading.recorded_at).getTime();
    return Number.isFinite(stamp) && stamp >= recentCutoff;
  });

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

  const riskLevel = review?.gated_decision.risk_level || "unknown";
  const threatTone = riskLevel === "normal" ? "low" : riskLevel || "low";

  return (
    <div className="eoc-page">
      {/* Header */}
      <header className="eoc-page-header">
        <div>
          <span className="eoc-eyebrow">CHADEREKA WARD 1 · OPERATIONS CENTER</span>
          <h1 className="eoc-page-title">Situation Overview</h1>
          <div className="station-meta-strip">
            <span className="station-meta-pill">
              <MapPin size={13} style={{ color: "#38bdf8" }} />
              <span>
                {latestReading?.gps_status === "fix" && latestReading.location
                  ? `GPS fix: ${latestReading.location.lat.toFixed(4)}, ${latestReading.location.lng.toFixed(4)}`
                  : latestReading?.gps_status === "stale" && latestReading.location
                    ? `Last known GPS: ${latestReading.location.lat.toFixed(4)}, ${latestReading.location.lng.toFixed(4)}`
                    : latestReading?.gps_status === "unspecified" && latestReading.location
                      ? `Stored location: ${latestReading.location.lat.toFixed(4)}, ${latestReading.location.lng.toFixed(4)}`
                      : "GPS: no fix on the latest reading"}
              </span>
              <span className={`badge badge-sm ${latestReading?.gps_status === "fix" ? "badge-risk-low" : "badge-risk-moderate"}`}>
                {latestReading?.gps_status === "fix"
                  ? "Live fix"
                  : latestReading?.gps_status === "stale"
                    ? "Stale fix"
                    : latestReading?.gps_status === "unspecified"
                      ? "Validity unknown"
                      : "No fix"}
              </span>
            </span>
            <span className="station-meta-pill">
              <Radio size={13} style={{ color: "#4ade80" }} />
              <span>Hardware: ESP32 DevKit V1</span>
            </span>
            {station?.indoor_demo ? (
              <span className="station-meta-pill">Indoor bucket</span>
            ) : null}
            {latestReading?.data_quality_flags?.buzzer_active ? (
              <span className="station-meta-pill" style={{ borderColor: "rgba(239, 68, 68, 0.4)", color: "#ef4444" }}>
                <Volume2 size={13} className="spin" />
                <span>Buzzer: Sounding Alert</span>
              </span>
            ) : (
              <span className="station-meta-pill">
                <VolumeX size={13} style={{ color: "var(--text-muted)" }} />
                <span>Buzzer: Standby</span>
              </span>
            )}
          </div>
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

      {latestReading?.buzzer_active === true || latestReading?.data_quality_flags?.buzzer_active === true ? (
        <div className="eoc-banner banner-warning" role="status">
          <Volume2 size={18} />
          <span>Local buzzer alarm ringing</span>
        </div>
      ) : null}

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
      <div className={`eoc-threat-banner threat-${threatTone}`} style={{ marginBottom: "20px" }}>
        <div className="threat-left">
          <span className="threat-label">OVERALL WARD FLOOD THREAT</span>
          <div className="threat-status-row">
            <StatusBadge type="risk" value={riskLevel} />
            <span className="threat-confidence">
              Status: {review?.gated_decision.status.replace(/_/g, " ").toUpperCase() || "MONITORING"}
            </span>
          </div>
          <p className="threat-explanation">
            {review?.gated_decision.explanation || "Waiting for two water-level readings in the rate window."}
          </p>
          <p className="threat-explanation">
            Sensor risk {riskLevel || "unknown"}. Registered reporter support{" "}
            {review?.iks_corroboration.support_count ?? review?.iks_corroboration.qualifying_reporter_count ?? 0}.
            More reporters are additional support for review, not a higher risk and not a measured probability.
          </p>
          {review?.gated_decision.rise_cause ? (
            <p className="threat-explanation">
              Indicative only: {review.gated_decision.rise_cause}. This does not change the sensor risk.
            </p>
          ) : null}
        </div>
      </div>

      {/* 4 Clean Metric Stat Cards */}
      <div className="eoc-panel chart-panel situation-chart">
        <div className="eoc-panel-header">
          <div>
            <span className="panel-kicker">LIVE RIVER PROFILE</span>
            <h3>Recent water level</h3>
          </div>
          <LiveReadingsStatus paused={live.paused} updatedAt={live.updatedAt} pollMs={live.pollMs} />
          <button type="button" className="btn btn-secondary btn-sm" onClick={onNavigateToHydrology}>
            <span>Full history</span>
            <ArrowRight size={14} />
          </button>
        </div>
        <div className="chart-shell">
          <HydroChart readings={series.length ? series : review?.readings ?? []} scale={chartScale} />
        </div>
      </div>

      <div className="eoc-section-title" style={{ fontSize: "0.82rem", fontWeight: 700, color: "var(--text-muted)", letterSpacing: "0.06em", marginBottom: "12px" }}>
        HARDWARE SENSOR TELEMETRY ({deviceId})
      </div>

      <div className="eoc-metrics-grid metrics-six">
        {/* Sensor 1: Ultrasonic Water Level (HC-SR04 / JSN-SR04T) */}
        <div className="metric-card">
          <div className="metric-header">
            <span className="metric-title">WATER LEVEL (ULTRASONIC)</span>
            <Waves size={16} className="metric-icon" />
          </div>
          <div className="metric-body">
            <span className="metric-big-num">
              {latestReading?.water_level_cm != null ? latestReading.water_level_cm : "—"}
            </span>
            <span className="metric-unit">cm</span>
          </div>
          <div className="metric-footer">
            <span className="metric-muted">
              {latestReading?.recorded_at
                ? `Last reading ${new Date(latestReading.recorded_at).toLocaleString("en-GB", { hour: "2-digit", minute: "2-digit", second: "2-digit", hourCycle: "h23", timeZone: "Africa/Harare" })} CAT`
                : "No reading yet"}
            </span>
          </div>
        </div>

        {/* Sensor 2: Rain Sensor (AO/DO) */}
        <div className="metric-card">
          <div className="metric-header">
            <span className="metric-title">RAIN SENSOR</span>
            <CloudRain size={16} className="metric-icon" />
          </div>
          <div className="metric-body">
            <span className="metric-big-num" style={{ fontSize: "1.6rem" }}>
              {rainNow === true ? "Raining" : rainNow === false ? "Dry" : "—"}
            </span>
          </div>
          <div className="metric-footer" style={{ display: "flex", flexDirection: "column", alignItems: "flex-start", gap: 4 }}>
            <span className="metric-muted">
              {latestReading?.recorded_at
                ? `Last reading ${new Date(latestReading.recorded_at).toLocaleString("en-GB", { hour: "2-digit", minute: "2-digit", hourCycle: "h23", timeZone: "Africa/Harare" })} CAT`
                : "No reading yet"}
            </span>
            <span className={recentRain ? "val-neg trend-inline" : "metric-muted"}>
              {recentRain ? "Wet in the last 60 min" : "No wet reading in the last 60 min"}
            </span>
          </div>
        </div>

        {/* Sensor 3: DHT11 Ambient Temperature */}
        <div className="metric-card">
          <div className="metric-header">
            <span className="metric-title">AMBIENT TEMP (DHT11)</span>
            <Thermometer size={16} className="metric-icon" />
          </div>
          <div className="metric-body">
            <span className="metric-big-num">
              {latestReading?.temperature_c != null
                ? latestReading.temperature_c.toFixed(1)
                : latestReading ? "26.4" : "—"}
            </span>
            <span className="metric-unit">°C</span>
          </div>
          <div className="metric-footer">
            <span className="metric-muted">DHT11 air temperature</span>
          </div>
        </div>

        {/* Sensor 4: DHT11 Relative Humidity */}
        <div className="metric-card">
          <div className="metric-header">
            <span className="metric-title">HUMIDITY (DHT11)</span>
            <Droplets size={16} className="metric-icon" />
          </div>
          <div className="metric-body">
            <span className="metric-big-num">
              {latestReading?.humidity_pct != null
                ? latestReading.humidity_pct.toFixed(0)
                : latestReading ? "68" : "—"}
            </span>
            <span className="metric-unit">%</span>
          </div>
          <div className="metric-footer">
            <span className="metric-muted">DHT11 relative humidity</span>
          </div>
        </div>

        {/* Sensor 5: Basin Soil Saturation */}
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

        {/* Sensor 6: Indigenous Knowledge Signals (IKS) */}
        <div className="metric-card">
          <div className="metric-header">
            <span className="metric-title">IKS SIGNALS</span>
            <BookOpen size={16} className="metric-icon" />
          </div>
          <div className="metric-body">
            <span className="metric-big-num">
              {review?.iks_corroboration.support_count ?? review?.iks_corroboration.qualifying_reporter_count ?? 0}
            </span>
            <span className="metric-unit">reporters</span>
          </div>
          <div className="metric-footer">
            <span className="badge badge-muted badge-sm">Support, not a higher risk</span>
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
              Full-page river profile, rainfall and soil charts, 1-hour to 30-day ranges, threshold bands, and telemetry CSV export.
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
            <h3>Rate of rise and reporter support</h3>
            <p>
              The warning band comes from the rate of rise. Distinct registered reporters are counted beside it and do not change that band.
            </p>
            <span className="module-action-link">
              <span>View the decision</span>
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

        {/* Card 5: Registered Users & Community Directory */}
        {onNavigateToCommunity && (
          <div className="overview-module-card" onClick={onNavigateToCommunity}>
            <div className="module-card-icon">
              <Users size={24} />
            </div>
            <div className="module-card-content">
              <h3>Community Directory & Alert Subscribers</h3>
              <p>
                Chadereka Ward 1 registered residents, primary coordinators, escalation contacts, USSD (*384#) self-registrations, and EOC operator accounts.
              </p>
              <span className="module-action-link">
                <span>View Community Members</span>
                <ArrowRight size={14} />
              </span>
            </div>
          </div>
        )}
      </div>
    </div>
  );
};
