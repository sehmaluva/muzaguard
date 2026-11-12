import React, { useEffect, useMemo, useState } from "react";
import { ArrowDown, ArrowUp, Download, RefreshCw, Waves } from "lucide-react";
import { ClimateChart } from "../components/charts/ClimateChart";
import { HydroChart } from "../components/charts/HydroChart";
import { LIVE_CHART_MINUTES, chartScaleFor } from "../components/charts/chartData";
import { Pagination } from "../components/Pagination";
import { LiveReadingsStatus } from "../components/LiveReadingsStatus";
import { LIVE_READING_POLL_MS, useLiveDeviceReadings } from "../hooks/useLiveReadings";
import { useStationProfile } from "../hooks/useStationProfile";
import { Reading } from "../types";

interface HydrologyPageProps {
  token: string;
  deviceId: string;
  onDeviceChange: (id: string) => void;
}

type TimeRangePreset = "15m" | "1h" | "6h" | "24h" | "7d" | "30d" | "all";

const RANGES: TimeRangePreset[] = ["15m", "1h", "6h", "24h", "7d", "30d", "all"];

const MINUTE_MS = 60 * 1000;
const RANGE_MS: Record<TimeRangePreset, number | null> = {
  "15m": 15 * MINUTE_MS,
  "1h": 60 * MINUTE_MS,
  "6h": 6 * 60 * MINUTE_MS,
  "24h": 24 * 60 * MINUTE_MS,
  "7d": 7 * 24 * 60 * MINUTE_MS,
  "30d": 30 * 24 * 60 * MINUTE_MS,
  all: null,
};

export const HydrologyPage: React.FC<HydrologyPageProps> = ({
  token,
  deviceId,
  onDeviceChange,
}) => {
  const [selectedRange, setSelectedRange] = useState<TimeRangePreset>("15m");
  const [hovered, setHovered] = useState<Reading | null>(null);
  // 15M keeps the newest 600 readings so the live demo graph never goes blank.
  const rangeMs = selectedRange === "15m" ? undefined : RANGE_MS[selectedRange];
  const live = useLiveDeviceReadings(
    token,
    deviceId,
    600,
    selectedRange === "15m" || selectedRange === "1h" ? LIVE_READING_POLL_MS : 30_000,
    rangeMs,
  );
  const station = useStationProfile(token, deviceId);
  const stationName = station?.name?.trim() || deviceId;
  const chartScale = chartScaleFor();
  const readings = live.readings;

  useEffect(() => {
    setSelectedRange("15m");
    setHovered(null);
  }, [deviceId]);
  const error = live.error;

  const visibleReadings = useMemo(() => {
    if (!readings.length || selectedRange === "all") return readings;
    const latestTime = new Date(readings[readings.length - 1].recorded_at).getTime();
    const windows: Record<Exclude<TimeRangePreset, "all">, number> = {
      "15m": LIVE_CHART_MINUTES * 60 * 1000,
      "1h": 60 * 60 * 1000,
      "6h": 6 * 60 * 60 * 1000,
      "24h": 24 * 60 * 60 * 1000,
      "7d": 7 * 24 * 60 * 60 * 1000,
      "30d": 30 * 24 * 60 * 60 * 1000,
    };
    const minTime = latestTime - windows[selectedRange];
    const filtered = readings.filter((reading) => new Date(reading.recorded_at).getTime() >= minTime);
    return filtered.length > 0 ? filtered : readings.slice(-50);
  }, [readings, selectedRange]);

  const stats = useMemo(() => {
    const newest = visibleReadings[visibleReadings.length - 1];
    const levels = visibleReadings
      .map((reading) => reading.water_level_cm)
      .filter((value): value is number => value != null);
    let rate = 0;
    if (visibleReadings.length >= 2) {
      const last = visibleReadings[visibleReadings.length - 1];
      const prev = [...visibleReadings].reverse().find((reading, index) => index > 0 && reading.water_level_cm != null && last.water_level_cm != null);
      if (last.water_level_cm != null && prev?.water_level_cm != null) {
        const minutes = (new Date(last.recorded_at).getTime() - new Date(prev.recorded_at).getTime()) / 60000;
        if (minutes > 0) rate = (last.water_level_cm - prev.water_level_cm) / minutes;
      }
    }
    return {
      min: levels.length ? Math.min(...levels) : 0,
      max: levels.length ? Math.max(...levels) : 0,
      avg: levels.length ? levels.reduce((sum, value) => sum + value, 0) / levels.length : 0,
      current: newest?.water_level_cm ?? null,
      rate,
      lastAt: newest?.recorded_at ?? "",
    };
  }, [visibleReadings]);

  const activeReading = hovered ?? visibleReadings[visibleReadings.length - 1] ?? null;

  const handleExportCsv = () => {
    if (!visibleReadings.length) return;
    const headers = [
      "ID",
      "Device ID",
      "Timestamp",
      "Water Level (cm)",
      "Rain sensor",
      "Temp (°C)",
      "Humidity (%)",
      "Soil Moisture (%)",
      "Latitude",
      "Longitude",
    ];
    const rows = visibleReadings.map((reading) => [
      reading.id,
      reading.device_id,
      reading.recorded_at,
      reading.water_level_cm ?? "",
      reading.rain_detected === true || reading.data_quality_flags?.rain_detected ? "Raining" : reading.rain_detected === false ? "Dry" : "",
      reading.temperature_c ?? "",
      reading.humidity_pct ?? "",
      reading.soil_moisture_pct ?? "",
      reading.location?.lat ?? "",
      reading.location?.lng ?? "",
    ]);
    const csvContent = [headers.join(","), ...rows.map((row) => row.join(","))].join("\n");
    const link = document.createElement("a");
    link.setAttribute("href", `data:text/csv;charset=utf-8,${encodeURI(csvContent)}`);
    link.setAttribute("download", `water_level_${deviceId}_${Date.now()}.csv`);
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
  };

  const formatDate = (isoString?: string) => {
    if (!isoString) return "";
    return new Date(isoString).toLocaleString("en-GB", {
      day: "2-digit",
      month: "short",
      hour: "2-digit",
      minute: "2-digit",
    });
  };

  // Pagination for readings table
  const [logPage, setLogPage] = useState<number>(1);
  const [logPageSize, setLogPageSize] = useState<number>(25);

  useEffect(() => {
    setLogPage(1);
  }, [selectedRange, deviceId]);

  const sortedReadings = useMemo(() => {
    return [...visibleReadings].reverse();
  }, [visibleReadings]);

  const paginatedReadings = useMemo(() => {
    const start = (logPage - 1) * logPageSize;
    return sortedReadings.slice(start, start + logPageSize);
  }, [sortedReadings, logPage, logPageSize]);

  return (
    <div className="eoc-page">
      <header className="eoc-page-header">
        <div>
          <span className="eoc-eyebrow">HYDROLOGY</span>
          <h1 className="eoc-page-title">Water level history</h1>
        </div>
        <div className="eoc-header-controls">
          <div className="station-selector-wrap">
            <label htmlFor="hydro-station">Node</label>
            <input
              id="hydro-station"
              type="text"
              value={deviceId}
              onChange={(event) => onDeviceChange(event.target.value)}
              className="eoc-input station-input"
            />
          </div>
          <LiveReadingsStatus paused={live.paused} updatedAt={live.updatedAt} pollMs={live.pollMs} />
          <button type="button" className="btn btn-secondary" onClick={() => { void live.refresh(); }}>
            <RefreshCw size={14} />
            <span>Sync</span>
          </button>
          <button
            type="button"
            className="btn btn-secondary"
            onClick={handleExportCsv}
            disabled={!visibleReadings.length}
          >
            <Download size={14} />
            <span>CSV</span>
          </button>
        </div>
      </header>

      {error ? (
        <div className="eoc-banner banner-danger" role="alert">
          <span>{error}</span>
        </div>
      ) : null}

      <div className="eoc-metrics-grid metrics-quad">
        <div className="metric-card">
          <div className="metric-header">
            <span className="metric-title">CURRENT LEVEL</span>
            <Waves size={16} className="metric-icon" />
          </div>
          <div className="metric-body">
            <span className="metric-big-num">{stats.current != null ? stats.current.toFixed(1) : "—"}</span>
            <span className="metric-unit">cm</span>
          </div>
          <div className="metric-footer">
            {stats.rate > 0 ? (
              <span className="val-pos trend-inline">
                <ArrowUp size={13} /> +{stats.rate.toFixed(2)} cm/min
              </span>
            ) : stats.rate < 0 ? (
              <span className="val-neg trend-inline">
                <ArrowDown size={13} /> {stats.rate.toFixed(2)} cm/min
              </span>
            ) : (
              <span className="metric-muted">Stable</span>
            )}
            {stats.lastAt ? <span className="metric-muted">Last reading {formatDate(stats.lastAt)}</span> : null}
          </div>
        </div>
        <div className="metric-card">
          <div className="metric-header">
            <span className="metric-title">PEAK IN WINDOW</span>
            <span className="badge badge-risk-high badge-sm">Danger ≥25 cm</span>
          </div>
          <div className="metric-body">
            <span className="metric-big-num">{stats.max ? stats.max.toFixed(1) : "—"}</span>
            <span className="metric-unit">cm</span>
          </div>
          <div className="metric-footer">
            <span className="metric-muted">Peak in selected range</span>
          </div>
        </div>
        <div className="metric-card">
          <div className="metric-header">
            <span className="metric-title">AVERAGE</span>
          </div>
          <div className="metric-body">
            <span className="metric-big-num">{stats.avg ? stats.avg.toFixed(1) : "—"}</span>
            <span className="metric-unit">cm</span>
          </div>
          <div className="metric-footer">
            <span className="metric-muted">Minimum {stats.min.toFixed(1)} cm</span>
          </div>
        </div>
        <div className="metric-card">
          <div className="metric-header">
            <span className="metric-title">POINTS</span>
          </div>
          <div className="metric-body">
            <span className="metric-big-num">{visibleReadings.length}</span>
          </div>
          <div className="metric-footer">
            <span className="metric-muted">Hover for one reading</span>
          </div>
        </div>
      </div>

      <div className="eoc-panel chart-panel">
        <div className="eoc-panel-header">
          <div>
            <span className="panel-kicker">WATER LEVEL</span>
            <h3>{stationName} water level</h3>
          </div>
          <div className="graph-controls-bar">
            <div className="eoc-pill-tabs" role="tablist" aria-label="Time range">
              {RANGES.map((range) => (
                <button
                  key={range}
                  type="button"
                  className={`pill-tab ${selectedRange === range ? "active" : ""}`}
                  onClick={() => {
                    setSelectedRange(range);
                  }}
                >
                  {range.toUpperCase()}
                </button>
              ))}
            </div>
          </div>
        </div>
        <div className="chart-shell">
          <HydroChart readings={visibleReadings} onActive={setHovered} scale={chartScale} />
          <div className="chart-legend" aria-hidden="true">
            <span><i className="swatch swatch-river" /> River level</span>
            <span><i className="swatch swatch-watch" /> {chartScale.watchLabel}</span>
            <span><i className="swatch swatch-danger" /> {chartScale.dangerLabel}</span>
          </div>
        </div>
        {activeReading ? (
          <div className="graph-inspector-card">
            <div className="inspector-item">
              <span className="inspector-label">Time</span>
              <span className="inspector-value">{formatDate(activeReading.recorded_at)}</span>
            </div>
            <div className="inspector-item">
              <span className="inspector-label">Level</span>
              <span className="inspector-value val-strong">
                {activeReading.water_level_cm != null ? `${activeReading.water_level_cm.toFixed(1)} cm` : "—"}
              </span>
            </div>
            <div className="inspector-item">
              <span className="inspector-label">Rain sensor</span>
              <span className="inspector-value">
                {activeReading.rain_detected === true || activeReading.data_quality_flags?.rain_detected
                  ? "Raining"
                  : activeReading.rain_detected === false || activeReading.data_quality_flags?.rain_detected === false
                    ? "Dry"
                    : "—"}
              </span>
            </div>
            <div className="inspector-item">
              <span className="inspector-label">Soil</span>
              <span className="inspector-value">
                {activeReading.soil_moisture_pct != null ? `${activeReading.soil_moisture_pct}%` : "—"}
              </span>
            </div>
          </div>
        ) : null}
      </div>

      <div className="hydro-secondary-grid">
        <div className="eoc-panel chart-panel">
          <div className="eoc-panel-header">
            <div>
              <span className="panel-kicker">CATCHMENT</span>
              <h3>Rainfall and soil moisture</h3>
            </div>
            <div className="chart-legend chart-legend-inline">
              <span><i className="swatch swatch-rain" /> Rain mm</span>
              <span><i className="swatch swatch-soil" /> Soil %</span>
            </div>
          </div>
          <div className="chart-shell">
            <ClimateChart readings={visibleReadings} />
          </div>
        </div>

        <div className="eoc-panel">
          <div className="eoc-panel-header">
            <div>
              <span className="panel-kicker">READING LOG</span>
              <h3>{visibleReadings.length} records</h3>
            </div>
          </div>
          <div className="table-responsive reading-log">
            <table className="eoc-table">
              <thead>
                <tr>
                  <th>Time</th>
                  <th>Level (cm)</th>
                  <th>Rain (mm)</th>
                  <th>Temp (°C)</th>
                  <th>Humidity</th>
                  <th>Soil</th>
                  <th>Status</th>
                </tr>
              </thead>
              <tbody>
                {paginatedReadings.map((reading) => {
                  const value = reading.water_level_cm;
                  const status = value == null ? "UNKNOWN" : value >= chartScale.danger ? "DANGER" : value >= chartScale.watch ? "WATCH" : "NORMAL";
                  return (
                    <tr key={reading.id}>
                      <td>{formatDate(reading.recorded_at)}</td>
                      <td><strong>{value == null ? "—" : value.toFixed(1)}</strong></td>
                      <td>{reading.rain_detected === true || reading.data_quality_flags?.rain_detected ? "Raining" : reading.rain_detected === false || reading.data_quality_flags?.rain_detected === false ? "Dry" : "—"}</td>
                      <td>{reading.temperature_c != null ? `${reading.temperature_c.toFixed(1)}°C` : "—"}</td>
                      <td>{reading.humidity_pct != null ? `${reading.humidity_pct.toFixed(0)}%` : "—"}</td>
                      <td>{reading.soil_moisture_pct ?? 0}%</td>
                      <td>
                        <span
                          className={`badge badge-sm ${
                            status === "DANGER"
                              ? "badge-risk-high"
                              : status === "WATCH"
                                ? "badge-risk-moderate"
                                : status === "UNKNOWN"
                                  ? "badge-muted"
                                  : "badge-risk-low"
                          }`}
                        >
                          {status}
                        </span>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>

          {sortedReadings.length > 0 && (
            <Pagination
              currentPage={logPage}
              totalItems={sortedReadings.length}
              pageSize={logPageSize}
              onPageChange={setLogPage}
              onPageSizeChange={setLogPageSize}
              pageSizeOptions={[15, 25, 50, 100]}
              itemLabel="telemetry records"
            />
          )}
        </div>
      </div>
    </div>
  );
};
