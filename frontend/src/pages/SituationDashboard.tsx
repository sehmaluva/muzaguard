import React, { useEffect, useState } from "react";
import {
  AlertCircle,
  AlertTriangle,
  ArrowRight,
  BookOpen,
  CheckCircle2,
  CloudRain,
  Cpu,
  Droplets,
  MapPin,
  Maximize2,
  Minimize2,
  RefreshCw,
  Thermometer,
  Users,
  Volume2,
  VolumeX,
  Waves,
} from "lucide-react";
import { HydroChart } from "../components/charts/HydroChart";
import {
  LIVE_CHART_MINUTES,
  chartScaleFor,
  recentChartReadings,
} from "../components/charts/chartData";
import { StatusBadge } from "../components/StatusBadge";
import { LiveReadingsStatus } from "../components/LiveReadingsStatus";
import { NodeMap } from "../components/NodeMap";
import { LIVE_READING_POLL_MS, useLiveDeviceReadings } from "../hooks/useLiveReadings";
import { useStationProfile } from "../hooks/useStationProfile";
import { api } from "../services/api";
import { AlertRecord, MonitoringNodeSummary, Reading, ReviewPacket } from "../types";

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
  onAllClear?: () => Promise<string>;
  onNavigateToHydrology: () => void;
  onNavigateToForecast: () => void;
  onNavigateToIks: () => void;
  onNavigateToAlerts: () => void;
  onNavigateToCommunity?: () => void;
}

function HelpTip({ label }: { label: string }) {
  return (
    <button type="button" className="help-tip" title={label} aria-label={label}>
      ?
    </button>
  );
}

function plateWet(reading?: Reading | null) {
  if (!reading) return null;
  if (typeof reading.rain_detected === "boolean") return reading.rain_detected;
  const flag = reading.data_quality_flags?.rain_detected;
  return typeof flag === "boolean" ? flag : null;
}

function buzzerOn(reading?: Reading | null) {
  if (!reading) return false;
  return reading.buzzer_active === true || reading.data_quality_flags?.buzzer_active === true;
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
  onAllClear,
  onNavigateToHydrology,
  onNavigateToForecast,
  onNavigateToIks,
  onNavigateToAlerts,
  onNavigateToCommunity,
}) => {
  const [isRefreshing, setIsRefreshing] = useState(false);
  const [isQueueing, setIsQueueing] = useState(false);
  const [actionMessage, setActionMessage] = useState<string | null>(null);
  const [nodes, setNodes] = useState<MonitoringNodeSummary[]>([]);
  const [mapEnlarged, setMapEnlarged] = useState(false);
  const [tilesFailed, setTilesFailed] = useState(false);
  const station = useStationProfile(token, deviceId);
  const stationName = station?.name?.trim() || deviceId;
  const live = useLiveDeviceReadings(token, deviceId, {
    pageSize: 600,
    pollMs: LIVE_READING_POLL_MS,
    rangeMs: LIVE_CHART_MINUTES * 60 * 1000,
    maxPoints: 600,
  });
  const series = recentChartReadings(live.readings, LIVE_CHART_MINUTES);
  const chartScale = chartScaleFor();

  const pendingAlerts = alerts.filter((a) => a.status === "pending");
  const newest = series.length ? series[series.length - 1] : live.readings[live.readings.length - 1];
  const latestReading = newest ?? readings.find((r) => r.device_id === deviceId);
  const rainNow = plateWet(latestReading);
  const riskLevel = review?.gated_decision.risk_level || "unknown";
  const reportCount = review?.iks_corroboration.report_count;
  const riskHelp =
    review?.gated_decision.explanation || "Need two readings in the rate window.";

  useEffect(() => {
    let cancelled = false;
    const load = () => {
      api
        .monitoringNodes(token)
        .then((body) => {
          if (!cancelled) setNodes(body.nodes);
        })
        .catch(() => {
          if (!cancelled) setNodes([]);
        });
    };
    load();
    const timer = window.setInterval(load, 30_000);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [token]);

  useEffect(() => {
    if (!mapEnlarged) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") setMapEnlarged(false);
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [mapEnlarged]);

  const handleRefresh = async () => {
    setIsRefreshing(true);
    setActionMessage(null);
    try {
      await onRefresh();
      await live.refresh();
    } finally {
      setIsRefreshing(false);
    }
  };

  const handleQueue = async () => {
    if (!canDecide || !onAllClear) return;
    setIsQueueing(true);
    setActionMessage(null);
    try {
      const msg = await onAllClear();
      setActionMessage(msg);
    } catch (err) {
      setActionMessage(err instanceof Error ? err.message : "All clear could not be saved.");
    } finally {
      setIsQueueing(false);
    }
  };

  const openStation = (id: string) => {
    onDeviceChange(id);
    setMapEnlarged(false);
  };

  const gpsTitle = !latestReading?.location
    ? "No GPS fix on the latest reading"
    : `${latestReading.gps_status === "fix" ? "GPS fix" : "Stored GPS"} ${latestReading.location.lat.toFixed(5)}, ${latestReading.location.lng.toFixed(5)}`;

  return (
    <div className="eoc-page">
      <header className="eoc-page-header">
        <div>
          <span className="eoc-eyebrow">CHADEREKA WARD 1</span>
          <h1 className="eoc-page-title">Situation Overview</h1>
          <p className="station-name-line">
            <MapPin size={14} aria-hidden="true" />
            <span>{stationName}</span>
            <HelpTip label={`${gpsTitle}. ESP32 station.`} />
          </p>
        </div>
        <div className="eoc-header-controls">
          <div className="station-selector-wrap">
            <label htmlFor="station-select">Node</label>
            <input
              id="station-select"
              type="text"
              value={deviceId}
              onChange={(e) => onDeviceChange(e.target.value)}
              className="eoc-input station-input"
              spellCheck={false}
              autoComplete="off"
            />
          </div>
          <button type="button" className="btn btn-secondary" onClick={handleRefresh} disabled={isRefreshing}>
            <RefreshCw size={14} className={isRefreshing ? "spin" : ""} />
            <span>{isRefreshing ? "Syncing…" : "Refresh"}</span>
          </button>
          {canDecide && onAllClear ? (
            <button type="button" className="btn btn-primary" onClick={handleQueue} disabled={isQueueing}>
              <AlertTriangle size={15} />
              <span>{isQueueing ? "Clearing…" : "All clear"}</span>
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

      {live.error ? (
        <div className="eoc-banner banner-warning" role="alert">
          <AlertCircle size={18} />
          <span>{live.error}</span>
        </div>
      ) : null}

      {pendingAlerts.length > 0 ? (
        <div className="eoc-banner banner-warning">
          <div className="banner-content">
            <AlertCircle size={20} className="banner-icon" />
            <strong>
              {pendingAlerts.length} warning{pendingAlerts.length === 1 ? "" : "s"} awaiting approval
            </strong>
          </div>
          <button type="button" className="btn btn-dark btn-sm" onClick={onNavigateToAlerts}>
            <span>Review</span>
            <ArrowRight size={14} />
          </button>
        </div>
      ) : null}

      <div className="eoc-metrics-grid metrics-six">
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
          <div className="metric-footer metric-footer-row">
            <StatusBadge type="risk" value={riskLevel} size="sm" />
            <HelpTip label={riskHelp} />
          </div>
        </div>

        <div className="metric-card">
          <div className="metric-header">
            <span className="metric-title">IKS REPORTS</span>
            <BookOpen size={16} className="metric-icon" />
          </div>
          <div className="metric-body">
            <span className="metric-big-num">{reportCount != null ? reportCount : "—"}</span>
          </div>
          <div className="metric-footer metric-footer-row">
            <span className="metric-muted">Received</span>
            <HelpTip label="Community reports received. They do not change sensor risk." />
          </div>
        </div>

        <div className="metric-card">
          <div className="metric-header">
            <span className="metric-title">TEMPERATURE</span>
            <Thermometer size={16} className="metric-icon" />
          </div>
          <div className="metric-body">
            <span className="metric-big-num">
              {latestReading?.temperature_c != null ? latestReading.temperature_c.toFixed(1) : "—"}
            </span>
            <span className="metric-unit">°C</span>
          </div>
          <div className="metric-footer">
            <span className="metric-muted">Air temperature</span>
          </div>
        </div>

        <div className="metric-card">
          <div className="metric-header">
            <span className="metric-title">HUMIDITY</span>
            <Droplets size={16} className="metric-icon" />
          </div>
          <div className="metric-body">
            <span className="metric-big-num">
              {latestReading?.humidity_pct != null ? latestReading.humidity_pct.toFixed(0) : "—"}
            </span>
            <span className="metric-unit">%</span>
          </div>
          <div className="metric-footer">
            <span className="metric-muted">Relative humidity</span>
          </div>
        </div>

        <div className="metric-card">
          <div className="metric-header">
            <span className="metric-title">RAIN</span>
            <CloudRain size={16} className="metric-icon" />
          </div>
          <div className="metric-body">
            <span className="metric-big-num metric-word">
              {rainNow === true ? "Raining" : rainNow === false ? "Dry" : "—"}
            </span>
          </div>
          <div className="metric-footer metric-footer-row">
            <span className="metric-muted">Wet / dry</span>
            <HelpTip label="Wet/dry sensor. Not millimetres of rain." />
          </div>
        </div>

        <div className="metric-card">
          <div className="metric-header">
            <span className="metric-title">BUZZER</span>
            {buzzerOn(latestReading) ? (
              <Volume2 size={16} className="metric-icon" />
            ) : (
              <VolumeX size={16} className="metric-icon" />
            )}
          </div>
          <div className="metric-body">
            <span className="metric-big-num metric-word">
              {latestReading ? (buzzerOn(latestReading) ? "Ringing" : "Standby") : "—"}
            </span>
          </div>
          <div className="metric-footer">
            <span className="metric-muted">Local station buzzer</span>
          </div>
        </div>
      </div>

      <div className="eoc-panel chart-panel situation-chart">
        <div className="eoc-panel-header">
          <div>
            <span className="panel-kicker">LIVE LEVEL</span>
            <h3>Water level</h3>
          </div>
          <LiveReadingsStatus
            paused={live.paused}
            updatedAt={live.updatedAt}
            pollMs={live.pollMs}
            socketConnected={live.socketConnected}
          />
          <button type="button" className="btn btn-secondary btn-sm" onClick={onNavigateToHydrology}>
            <span>Full history</span>
            <ArrowRight size={14} />
          </button>
        </div>
        <div className="chart-shell">
          <HydroChart readings={series} scale={chartScale} />
        </div>
      </div>

      <section className={`situation-map-stage${mapEnlarged ? " is-enlarged" : ""}`} aria-label="Station map">
        {mapEnlarged ? <button type="button" className="map-enlarge-backdrop" aria-label="Close map" onClick={() => setMapEnlarged(false)} /> : null}
        <div className="situation-map-frame">
          <div className="eoc-panel-header">
            <div>
              <span className="panel-kicker">MAP</span>
              <h3>Stations</h3>
            </div>
            <button
              type="button"
              className="btn btn-secondary btn-sm map-enlarge-btn"
              onClick={() => setMapEnlarged((open) => !open)}
              aria-pressed={mapEnlarged}
            >
              {mapEnlarged ? <Minimize2 size={14} /> : <Maximize2 size={14} />}
              <span>{mapEnlarged ? "Close" : "Enlarge"}</span>
            </button>
          </div>
          {tilesFailed ? <p className="nodes-empty">Map tiles failed. Station list is still available on Monitoring Nodes.</p> : null}
          <NodeMap
            nodes={nodes}
            selectedId={deviceId}
            onSelect={openStation}
            onOpen={openStation}
            onTileError={() => setTilesFailed(true)}
            onTileLoad={() => setTilesFailed(false)}
            layoutKey={mapEnlarged}
          />
        </div>
      </section>

      <div className="overview-links">
        <button type="button" className="overview-link" onClick={onNavigateToHydrology}>
          <Waves size={16} /> Water level history
        </button>
        <button type="button" className="overview-link" onClick={onNavigateToForecast}>
          <Cpu size={16} /> Risk decision
        </button>
        <button type="button" className="overview-link" onClick={onNavigateToIks}>
          <BookOpen size={16} /> Community reports
        </button>
        <button type="button" className="overview-link" onClick={onNavigateToAlerts}>
          <AlertTriangle size={16} /> Early warnings
        </button>
        {onNavigateToCommunity ? (
          <button type="button" className="overview-link" onClick={onNavigateToCommunity}>
            <Users size={16} /> Community directory
          </button>
        ) : null}
      </div>
    </div>
  );
};
