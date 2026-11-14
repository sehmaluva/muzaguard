import React, { useEffect, useMemo, useState } from "react";
import { ArrowDown, ArrowUp, Download, RefreshCw, Waves } from "lucide-react";
import { HydroChart } from "../components/charts/HydroChart";
import { WeatherChart } from "../components/charts/WeatherChart";
import { chartScaleFor, rainPlateLabel } from "../components/charts/chartData";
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

const RANGE_MS: Record<Exclude<TimeRangePreset, "all">, number> = {
  "15m": 15 * 60 * 1000,
  "1h": 60 * 60 * 1000,
  "6h": 6 * 60 * 60 * 1000,
  "24h": 24 * 60 * 60 * 1000,
  "7d": 7 * 24 * 60 * 60 * 1000,
  "30d": 30 * 24 * 60 * 60 * 1000,
};

const RANGE_POINTS: Record<TimeRangePreset, number> = {
  "15m": 600,
  "1h": 600,
  "6h": 800,
  "24h": 800,
  "7d": 1000,
  "30d": 1000,
  all: 1000,
};

function csvCell(value: string | number) {
  const text = String(value);
  if (/[",\n\r]/.test(text)) return `"${text.replace(/"/g, '""')}"`;
  return text;
}

function levelStatus(level: number | null | undefined, watch: number, danger: number) {
  if (level == null) return "UNKNOWN";
  if (level >= danger) return "DANGER";
  if (level >= watch) return "WATCH";
  return "NORMAL";
}

function StatusPill({ status }: { status: ReturnType<typeof levelStatus> }) {
  return (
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
  );
}

function formatReadingTime(isoString?: string) {
  if (!isoString) return "—";
  return new Date(isoString).toLocaleString("en-GB", {
    day: "2-digit",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export const HydrologyPage: React.FC<HydrologyPageProps> = ({
  token,
  deviceId,
  onDeviceChange,
}) => {
  const [selectedRange, setSelectedRange] = useState<TimeRangePreset>("15m");
  const [hovered, setHovered] = useState<Reading | null>(null);
  const maxPoints = RANGE_POINTS[selectedRange];
  const live = useLiveDeviceReadings(token, deviceId, {
    pageSize: maxPoints,
    pollMs: selectedRange === "15m" || selectedRange === "1h" ? LIVE_READING_POLL_MS : 30_000,
    // Start the 15-minute view from the latest samples, including an offline station.
    rangeMs: selectedRange === "15m" || selectedRange === "all" ? null : RANGE_MS[selectedRange],
    maxPoints: selectedRange === "15m" ? undefined : maxPoints,
  });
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
    const minTime = latestTime - RANGE_MS[selectedRange];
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
    const headers = ["Time", "Level (cm)", "Rain", "Temp (°C)", "Humidity (%)", "Status"];
    const rows = visibleReadings.map((reading) => [
      formatReadingTime(reading.recorded_at),
      reading.water_level_cm == null ? "—" : reading.water_level_cm.toFixed(1),
      rainPlateLabel(reading),
      reading.temperature_c == null ? "—" : reading.temperature_c.toFixed(1),
      reading.humidity_pct == null ? "—" : reading.humidity_pct.toFixed(0),
      levelStatus(reading.water_level_cm, chartScale.watch, chartScale.danger),
    ]);
    const csvContent = [headers, ...rows].map((row) => row.map(csvCell).join(",")).join("\n");
    const link = document.createElement("a");
    link.setAttribute("href", `data:text/csv;charset=utf-8,${encodeURI(csvContent)}`);
    link.setAttribute("download", `water_level_${deviceId}_${Date.now()}.csv`);
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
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
          <LiveReadingsStatus
            paused={live.paused}
            updatedAt={live.updatedAt}
            pollMs={live.pollMs}
            socketConnected={live.socketConnected}
          />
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
            {stats.lastAt ? <span className="metric-muted">Last reading {formatReadingTime(stats.lastAt)}</span> : null}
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
              <span className="inspector-value">{formatReadingTime(activeReading.recorded_at)}</span>
            </div>
            <div className="inspector-item">
              <span className="inspector-label">Level</span>
              <span className="inspector-value val-strong">
                {activeReading.water_level_cm != null ? `${activeReading.water_level_cm.toFixed(1)} cm` : "—"}
              </span>
            </div>
            <div className="inspector-item">
              <span className="inspector-label">Rain</span>
              <span className="inspector-value">{rainPlateLabel(activeReading)}</span>
            </div>
            <div className="inspector-item">
              <span className="inspector-label">Temp</span>
              <span className="inspector-value">
                {activeReading.temperature_c != null ? `${activeReading.temperature_c.toFixed(1)} °C` : "—"}
              </span>
            </div>
            <div className="inspector-item">
              <span className="inspector-label">Humidity</span>
              <span className="inspector-value">
                {activeReading.humidity_pct != null ? `${activeReading.humidity_pct.toFixed(0)}%` : "—"}
              </span>
            </div>
            <div className="inspector-item">
              <span className="inspector-label">Status</span>
              <StatusPill status={levelStatus(activeReading.water_level_cm, chartScale.watch, chartScale.danger)} />
            </div>
          </div>
        ) : null}
      </div>

      <div className="hydro-secondary-grid">
        <div className="eoc-panel chart-panel">
          <div className="eoc-panel-header">
            <div>
              <span className="panel-kicker">STATION WEATHER</span>
              <h3>Temperature, humidity, and rain plate</h3>
            </div>
            <div className="chart-legend chart-legend-inline">
              <span><i className="swatch swatch-temp" /> Temp °C</span>
              <span><i className="swatch swatch-humidity" /> Humidity %</span>
              <span><i className="swatch swatch-plate" /> Rain plate wet</span>
            </div>
          </div>
          <div className="chart-shell">
            <WeatherChart readings={visibleReadings} />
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
                  <th>Rain</th>
                  <th>Temp (°C)</th>
                  <th>Humidity</th>
                  <th>Status</th>
                </tr>
              </thead>
              <tbody>
                {paginatedReadings.map((reading) => {
                  const value = reading.water_level_cm;
                  const status = levelStatus(value, chartScale.watch, chartScale.danger);
                  return (
                    <tr key={reading.id}>
                      <td>{formatReadingTime(reading.recorded_at)}</td>
                      <td><strong>{value == null ? "—" : value.toFixed(1)}</strong></td>
                      <td>{rainPlateLabel(reading)}</td>
                      <td>{reading.temperature_c != null ? `${reading.temperature_c.toFixed(1)}°C` : "—"}</td>
                      <td>{reading.humidity_pct != null ? `${reading.humidity_pct.toFixed(0)}%` : "—"}</td>
                      <td>
                        <StatusPill status={status} />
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
