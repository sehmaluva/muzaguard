import React, { useCallback, useEffect, useMemo, useState } from "react";
import { ArrowDown, ArrowUp, Download, RefreshCw, Waves } from "lucide-react";
import { ClimateChart } from "../components/charts/ClimateChart";
import { HydroChart } from "../components/charts/HydroChart";
import { Pagination } from "../components/Pagination";
import { api } from "../services/api";
import { Reading } from "../types";

interface HydrologyPageProps {
  token: string;
  deviceId: string;
  onDeviceChange: (id: string) => void;
}

type TimeRangePreset = "1h" | "6h" | "24h" | "7d" | "30d" | "all";

const RANGES: TimeRangePreset[] = ["1h", "6h", "24h", "7d", "30d", "all"];

export const HydrologyPage: React.FC<HydrologyPageProps> = ({
  token,
  deviceId,
  onDeviceChange,
}) => {
  const [readings, setReadings] = useState<Reading[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [selectedRange, setSelectedRange] = useState<TimeRangePreset>("all");
  const [hovered, setHovered] = useState<Reading | null>(null);

  const fetchReadings = useCallback(
    async (silent = false) => {
      if (!silent) setLoading(true);
      setError("");
      try {
        const res = await api.readingsHistory(token, deviceId, 1000);
        setReadings([...(res.results || [])].reverse());
      } catch (err) {
        if (!silent) {
          setError(err instanceof Error ? err.message : "Failed to load historical water level data.");
        }
      } finally {
        if (!silent) setLoading(false);
      }
    },
    [token, deviceId]
  );

  useEffect(() => {
    void fetchReadings();
    const timer = setInterval(() => {
      void fetchReadings(true);
    }, 3500);
    return () => clearInterval(timer);
  }, [fetchReadings]);

  const visibleReadings = useMemo(() => {
    if (!readings.length || selectedRange === "all") return readings;
    const latestTime = new Date(readings[readings.length - 1].recorded_at).getTime();
    const windows: Record<Exclude<TimeRangePreset, "all">, number> = {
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
    const levels = visibleReadings
      .map((reading) => reading.water_level_cm)
      .filter((value): value is number => value != null);
    if (!levels.length) return { min: 0, max: 0, avg: 0, current: 0, rate: 0 };
    const current = levels[levels.length - 1];
    let rate = 0;
    if (visibleReadings.length >= 2) {
      const last = visibleReadings[visibleReadings.length - 1];
      const prev = visibleReadings[visibleReadings.length - 2];
      if (last.water_level_cm != null && prev.water_level_cm != null) {
        const minutes = (new Date(last.recorded_at).getTime() - new Date(prev.recorded_at).getTime()) / 60000;
        if (minutes > 0) rate = (last.water_level_cm - prev.water_level_cm) / minutes;
      }
    }
    return {
      min: Math.min(...levels),
      max: Math.max(...levels),
      avg: levels.reduce((sum, value) => sum + value, 0) / levels.length,
      current,
      rate,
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
      "Rainfall (mm)",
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
      reading.rainfall_mm ?? "",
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
          <span className="eoc-eyebrow">STREAM MONITORING & HYDROLOGY</span>
          <h1 className="eoc-page-title">Water Level Analytics & History</h1>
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
          <button type="button" className="btn btn-secondary" onClick={() => void fetchReadings(false)} disabled={loading}>
            <RefreshCw size={14} className={loading ? "spin" : ""} />
            <span>{loading ? "Loading…" : "Sync"}</span>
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
            <span className="metric-big-num">{stats.current ? stats.current.toFixed(1) : "—"}</span>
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
          </div>
        </div>
        <div className="metric-card">
          <div className="metric-header">
            <span className="metric-title">PEAK IN WINDOW</span>
            <span className="badge badge-risk-high badge-sm">180 cm</span>
          </div>
          <div className="metric-body">
            <span className="metric-big-num">{stats.max ? stats.max.toFixed(1) : "—"}</span>
            <span className="metric-unit">cm</span>
          </div>
          <div className="metric-footer">
            <span className="metric-muted">Highest level in the selected range</span>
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
            <span className="metric-muted">Touch the curve for one reading</span>
          </div>
        </div>
      </div>

      <div className="eoc-panel chart-panel">
        <div className="eoc-panel-header">
          <div>
            <span className="panel-kicker">RIVER PROFILE</span>
            <h3>Musengezi water level</h3>
          </div>
          <div className="graph-controls-bar">
            <div className="eoc-pill-tabs" role="tablist" aria-label="Time range">
              {RANGES.map((range) => (
                <button
                  key={range}
                  type="button"
                  className={`pill-tab ${selectedRange === range ? "active" : ""}`}
                  onClick={() => setSelectedRange(range)}
                >
                  {range.toUpperCase()}
                </button>
              ))}
            </div>
          </div>
        </div>
        <div className="chart-shell">
          <HydroChart readings={visibleReadings} onActive={setHovered} />
          <div className="chart-legend" aria-hidden="true">
            <span><i className="swatch swatch-river" /> River level</span>
            <span><i className="swatch swatch-watch" /> Watch 140 cm</span>
            <span><i className="swatch swatch-danger" /> Danger 180 cm</span>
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
              <span className="inspector-label">Rain</span>
              <span className="inspector-value">
                {activeReading.rainfall_mm != null ? `${activeReading.rainfall_mm} mm` : "0.0 mm"}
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
                  const value = reading.water_level_cm ?? 0;
                  const status = value >= 180 ? "DANGER" : value >= 140 ? "WATCH" : "NORMAL";
                  return (
                    <tr key={reading.id}>
                      <td>{formatDate(reading.recorded_at)}</td>
                      <td><strong>{value.toFixed(1)}</strong></td>
                      <td>{reading.rainfall_mm ?? 0}</td>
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
