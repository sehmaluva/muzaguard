import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  ArrowDown,
  ArrowUp,
  Download,
  RefreshCw,
  RotateCcw,
  Waves,
  ZoomIn,
  ZoomOut,
} from "lucide-react";
import { api } from "../services/api";
import { Reading } from "../types";

interface HydrologyPageProps {
  token: string;
  deviceId: string;
  onDeviceChange: (id: string) => void;
}

type TimeRangePreset = "1h" | "6h" | "24h" | "7d" | "30d" | "all";

const SVG_WIDTH = 960;
const SVG_HEIGHT = 360;
const PADDING = { top: 30, right: 40, bottom: 40, left: 60 };
const GRAPH_WIDTH = SVG_WIDTH - PADDING.left - PADDING.right;
const GRAPH_HEIGHT = SVG_HEIGHT - PADDING.top - PADDING.bottom;
const Y_MIN = 0;

export const HydrologyPage: React.FC<HydrologyPageProps> = ({
  token,
  deviceId,
  onDeviceChange,
}) => {
  const [readings, setReadings] = useState<Reading[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [selectedRange, setSelectedRange] = useState<TimeRangePreset>("all");
  const [zoomLevel, setZoomLevel] = useState(1); // 1 = 100%, 2 = 200%, etc.
  const [windowOffset, setWindowOffset] = useState(0); // 0 to 100% position
  const [hoveredIndex, setHoveredIndex] = useState<number | null>(null);

  // Fetch readings for this device
  const fetchReadings = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      // Request up to 1000 historical readings
      const res = await api.readingsHistory(token, deviceId, 1000);
      // Backend returns newest first; reverse so oldest is first for plotting left-to-right
      const chronological = [...(res.results || [])].reverse();
      setReadings(chronological);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load historical water level data.");
    } finally {
      setLoading(false);
    }
  }, [token, deviceId]);

  useEffect(() => {
    void fetchReadings();
  }, [fetchReadings]);

  // Filter based on preset range
  const rangeFilteredReadings = useMemo(() => {
    if (!readings.length) return [];
    if (selectedRange === "all") return readings;

    const latestTime = new Date(readings[readings.length - 1].recorded_at).getTime();
    let cutoffMs = 0;
    if (selectedRange === "1h") cutoffMs = 1 * 60 * 60 * 1000;
    else if (selectedRange === "6h") cutoffMs = 6 * 60 * 60 * 1000;
    else if (selectedRange === "24h") cutoffMs = 24 * 60 * 60 * 1000;
    else if (selectedRange === "7d") cutoffMs = 7 * 24 * 60 * 60 * 1000;
    else if (selectedRange === "30d") cutoffMs = 30 * 24 * 60 * 60 * 1000;

    const minTime = latestTime - cutoffMs;
    const filtered = readings.filter((r) => new Date(r.recorded_at).getTime() >= minTime);
    return filtered.length > 0 ? filtered : readings.slice(-50);
  }, [readings, selectedRange]);

  // Apply zoom and window offset to the range-filtered dataset
  const visibleReadings = useMemo(() => {
    if (!rangeFilteredReadings.length) return [];
    if (zoomLevel <= 1) return rangeFilteredReadings;

    const count = rangeFilteredReadings.length;
    const windowSize = Math.max(10, Math.floor(count / zoomLevel));
    const maxStart = count - windowSize;
    const startIndex = Math.min(maxStart, Math.floor((windowOffset / 100) * maxStart));
    return rangeFilteredReadings.slice(startIndex, startIndex + windowSize);
  }, [rangeFilteredReadings, zoomLevel, windowOffset]);

  // Calculate statistics for the visible slice
  const stats = useMemo(() => {
    if (!visibleReadings.length) {
      return { min: 0, max: 0, avg: 0, current: 0, rate: 0 };
    }
    const levels = visibleReadings
      .map((r) => r.water_level_cm)
      .filter((v): v is number => v !== null && v !== undefined);

    if (!levels.length) {
      return { min: 0, max: 0, avg: 0, current: 0, rate: 0 };
    }

    const min = Math.min(...levels);
    const max = Math.max(...levels);
    const avg = levels.reduce((a, b) => a + b, 0) / levels.length;
    const current = levels[levels.length - 1];

    let rate = 0;
    if (visibleReadings.length >= 2) {
      const last = visibleReadings[visibleReadings.length - 1];
      const prev = visibleReadings[visibleReadings.length - 2];
      if (last.water_level_cm != null && prev.water_level_cm != null) {
        const timeDiffMin =
          (new Date(last.recorded_at).getTime() - new Date(prev.recorded_at).getTime()) / 60000;
        if (timeDiffMin > 0) {
          rate = (last.water_level_cm - prev.water_level_cm) / timeDiffMin;
        }
      }
    }

    return { min, max, avg, current, rate };
  }, [visibleReadings]);

  // Zoom actions
  const handleZoomIn = () => setZoomLevel((z) => Math.min(10, z + 0.5));
  const handleZoomOut = () => setZoomLevel((z) => Math.max(1, z - 0.5));
  const handleResetZoom = () => {
    setZoomLevel(1);
    setWindowOffset(0);
    setSelectedRange("all");
  };

  // CSV Export
  const handleExportCsv = () => {
    if (!visibleReadings.length) return;
    const headers = ["ID", "Device ID", "Timestamp", "Water Level (cm)", "Rainfall (mm)", "Soil Moisture (%)"];
    const rows = visibleReadings.map((r) => [
      r.id,
      r.device_id,
      r.recorded_at,
      r.water_level_cm ?? "",
      r.rainfall_mm ?? "",
      r.soil_moisture_pct ?? "",
    ]);
    const csvContent =
      "data:text/csv;charset=utf-8," +
      [headers.join(","), ...rows.map((e) => e.join(","))].join("\n");
    const encodedUri = encodeURI(csvContent);
    const link = document.createElement("a");
    link.setAttribute("href", encodedUri);
    link.setAttribute("download", `water_level_${deviceId}_${Date.now()}.csv`);
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
  };

  const formatDate = (isoString?: string) => {
    if (!isoString) return "";
    const d = new Date(isoString);
    return d.toLocaleString("en-GB", {
      day: "2-digit",
      month: "short",
      hour: "2-digit",
      minute: "2-digit",
    });
  };

  // Y-axis scale: fixed reference between 0 and 220 cm (or max value + 20)
  const yMax = Math.max(220, Math.ceil(stats.max / 20) * 20 + 20);

  const getYCoord = useCallback(
    (val: number) => {
      return PADDING.top + GRAPH_HEIGHT - ((val - Y_MIN) / (yMax - Y_MIN)) * GRAPH_HEIGHT;
    },
    [yMax]
  );

  const getXCoord = useCallback((index: number, total: number) => {
    if (total <= 1) return PADDING.left;
    return PADDING.left + (index / (total - 1)) * GRAPH_WIDTH;
  }, []);

  // Build SVG Path
  const linePoints = useMemo(() => {
    if (!visibleReadings.length) return "";
    return visibleReadings
      .map((r, i) => {
        const val = r.water_level_cm ?? 0;
        const x = getXCoord(i, visibleReadings.length);
        const y = getYCoord(val);
        return `${i === 0 ? "M" : "L"} ${x.toFixed(1)},${y.toFixed(1)}`;
      })
      .join(" ");
  }, [visibleReadings, getXCoord, getYCoord]);

  const areaPoints = useMemo(() => {
    if (!linePoints || !visibleReadings.length) return "";
    const firstX = getXCoord(0, visibleReadings.length);
    const lastX = getXCoord(visibleReadings.length - 1, visibleReadings.length);
    const bottomY = getYCoord(0);
    return `${linePoints} L ${lastX.toFixed(1)},${bottomY.toFixed(1)} L ${firstX.toFixed(1)},${bottomY.toFixed(1)} Z`;
  }, [linePoints, visibleReadings, getXCoord, getYCoord]);

  // Hover item
  const activeReading =
    hoveredIndex !== null && visibleReadings[hoveredIndex]
      ? visibleReadings[hoveredIndex]
      : visibleReadings[visibleReadings.length - 1] ?? null;

  return (
    <div className="eoc-page">
      <header className="eoc-page-header">
        <div>
          <span className="eoc-eyebrow">STREAM MONITORING & HYDROLOGY</span>
          <h1 className="eoc-page-title">Water Level Analytics & History</h1>
        </div>

        <div className="eoc-header-controls">
          <div className="station-selector-wrap">
            <label htmlFor="hydro-station">Node:</label>
            <input
              id="hydro-station"
              type="text"
              value={deviceId}
              onChange={(e) => onDeviceChange(e.target.value)}
              className="eoc-input station-input"
            />
          </div>

          <button
            type="button"
            className="btn btn-secondary"
            onClick={fetchReadings}
            disabled={loading}
          >
            <RefreshCw size={14} className={loading ? "spin" : ""} />
            <span>{loading ? "Loading…" : "Sync Data"}</span>
          </button>

          <button
            type="button"
            className="btn btn-secondary"
            onClick={handleExportCsv}
            disabled={!visibleReadings.length}
            title="Export visible data points to CSV"
          >
            <Download size={14} />
            <span>Export CSV</span>
          </button>
        </div>
      </header>

      {error ? (
        <div className="eoc-banner banner-danger" role="alert">
          <span>{error}</span>
        </div>
      ) : null}

      {/* Summary KPI Strip */}
      <div className="eoc-metrics-grid" style={{ marginBottom: "18px" }}>
        <div className="metric-card">
          <div className="metric-header">
            <span className="metric-title">CURRENT WATER LEVEL</span>
            <Waves size={16} className="metric-icon" />
          </div>
          <div className="metric-body">
            <span className="metric-big-num">
              {stats.current ? stats.current.toFixed(1) : "—"}
            </span>
            <span className="metric-unit">cm</span>
          </div>
          <div className="metric-footer">
            <span className="trend-indicator">
              {stats.rate > 0 ? (
                <span className="val-pos" style={{ display: "inline-flex", alignItems: "center", gap: 3 }}>
                  <ArrowUp size={13} /> +{stats.rate.toFixed(2)} cm/min
                </span>
              ) : stats.rate < 0 ? (
                <span className="val-neg" style={{ display: "inline-flex", alignItems: "center", gap: 3 }}>
                  <ArrowDown size={13} /> {stats.rate.toFixed(2)} cm/min
                </span>
              ) : (
                <span>Stable</span>
              )}
            </span>
          </div>
        </div>

        <div className="metric-card">
          <div className="metric-header">
            <span className="metric-title">PEAK RECORDED LEVEL</span>
            <span className="badge badge-risk-high badge-sm">180cm Threshold</span>
          </div>
          <div className="metric-body">
            <span className="metric-big-num">
              {stats.max ? stats.max.toFixed(1) : "—"}
            </span>
            <span className="metric-unit">cm</span>
          </div>
          <div className="metric-footer">
            <span className="metric-muted">Max level in selected window</span>
          </div>
        </div>

        <div className="metric-card">
          <div className="metric-header">
            <span className="metric-title">AVERAGE & MINIMUM</span>
            <span className="metric-muted">Normal: ~80cm</span>
          </div>
          <div className="metric-body">
            <span className="metric-big-num">
              {stats.avg ? stats.avg.toFixed(1) : "—"}
            </span>
            <span className="metric-unit">cm avg</span>
          </div>
          <div className="metric-footer">
            <span className="metric-muted">Minimum recorded: {stats.min.toFixed(1)} cm</span>
          </div>
        </div>
      </div>

      {/* Main Interactive Graph Panel */}
      <div className="eoc-panel" style={{ marginBottom: "22px" }}>
        <div className="eoc-panel-header" style={{ flexWrap: "wrap", gap: 12 }}>
          <div>
            <span className="panel-kicker">INTERACTIVE TIME SERIES</span>
            <h3>Musengezi River Water Level Profile (cm)</h3>
          </div>

          {/* Time range & Zoom Controls */}
          <div className="graph-controls-bar">
            {/* Range Presets */}
            <div className="eoc-pill-tabs">
              {(["1h", "6h", "24h", "7d", "30d", "all"] as TimeRangePreset[]).map((r) => (
                <button
                  key={r}
                  type="button"
                  className={`pill-tab ${selectedRange === r ? "active" : ""}`}
                  onClick={() => {
                    setSelectedRange(r);
                    setZoomLevel(1);
                    setWindowOffset(0);
                  }}
                >
                  {r.toUpperCase()}
                </button>
              ))}
            </div>

            {/* Zoom Action Buttons */}
            <div className="zoom-btn-group">
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                onClick={handleZoomIn}
                disabled={zoomLevel >= 10}
                title="Zoom in (+50%)"
              >
                <ZoomIn size={14} />
                <span>Zoom In</span>
              </button>

              <button
                type="button"
                className="btn btn-secondary btn-sm"
                onClick={handleZoomOut}
                disabled={zoomLevel <= 1}
                title="Zoom out (-50%)"
              >
                <ZoomOut size={14} />
                <span>Zoom Out</span>
              </button>

              <button
                type="button"
                className="btn btn-secondary btn-sm"
                onClick={handleResetZoom}
                title="Reset zoom to 100%"
              >
                <RotateCcw size={13} />
                <span>Reset</span>
              </button>
            </div>
          </div>
        </div>

        {/* Zoom Window Scrubber (shown when zoomed in) */}
        {zoomLevel > 1 ? (
          <div className="zoom-scrubber-bar">
            <span className="scrubber-label">
              Zoom: <strong>{(zoomLevel * 100).toFixed(0)}%</strong> — Pan Timeline:
            </span>
            <input
              type="range"
              min="0"
              max="100"
              value={windowOffset}
              onChange={(e) => setWindowOffset(Number(e.target.value))}
              className="timeline-slider"
              aria-label="Timeline pan scrubber"
            />
          </div>
        ) : null}

        {/* The SVG Graph */}
        <div className="graph-svg-container">
          {visibleReadings.length < 2 ? (
            <div className="empty-state">
              <p>No telemetry readings available for the selected time filter.</p>
            </div>
          ) : (
            <svg
              className="hydro-svg-chart"
              viewBox={`0 0 ${SVG_WIDTH} ${SVG_HEIGHT}`}
              preserveAspectRatio="xMidYMid meet"
              onMouseLeave={() => setHoveredIndex(null)}
            >
              <defs>
                <linearGradient id="waterAreaGradient" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="0%" stopColor="#84cc16" stopOpacity="0.4" />
                  <stop offset="100%" stopColor="#16a34a" stopOpacity="0.03" />
                </linearGradient>
              </defs>

              {/* Grid Lines & Y-axis labels */}
              {[0, 50, 100, 140, 180, 220].map((level) => {
                const y = getYCoord(level);
                return (
                  <g key={level} className="grid-group">
                    <line
                      x1={PADDING.left}
                      y1={y}
                      x2={SVG_WIDTH - PADDING.right}
                      y2={y}
                      stroke="#f1f5f9"
                      strokeWidth="1"
                    />
                    <text
                      x={PADDING.left - 10}
                      y={y + 4}
                      textAnchor="end"
                      fontSize="10"
                      fill="#94a3b8"
                      fontFamily="monospace"
                    >
                      {level}cm
                    </text>
                  </g>
                );
              })}

              {/* Threshold Reference Lines */}
              {/* Critical Danger Line: 180cm */}
              <line
                x1={PADDING.left}
                y1={getYCoord(180)}
                x2={SVG_WIDTH - PADDING.right}
                y2={getYCoord(180)}
                stroke="#dc2626"
                strokeWidth="1.5"
                strokeDasharray="4 4"
              />
              <text
                x={SVG_WIDTH - PADDING.right + 6}
                y={getYCoord(180) + 3}
                fill="#dc2626"
                fontSize="9"
                fontWeight="700"
              >
                180cm DANGER
              </text>

              {/* Warning Alert Line: 140cm */}
              <line
                x1={PADDING.left}
                y1={getYCoord(140)}
                x2={SVG_WIDTH - PADDING.right}
                y2={getYCoord(140)}
                stroke="#d97706"
                strokeWidth="1.5"
                strokeDasharray="4 4"
              />
              <text
                x={SVG_WIDTH - PADDING.right + 6}
                y={getYCoord(140) + 3}
                fill="#d97706"
                fontSize="9"
                fontWeight="700"
              >
                140cm ALERT
              </text>

              {/* Normal Baseline: 80cm */}
              <line
                x1={PADDING.left}
                y1={getYCoord(80)}
                x2={SVG_WIDTH - PADDING.right}
                y2={getYCoord(80)}
                stroke="#059669"
                strokeWidth="1"
                strokeDasharray="2 2"
              />
              <text
                x={SVG_WIDTH - PADDING.right + 6}
                y={getYCoord(80) + 3}
                fill="#059669"
                fontSize="9"
              >
                80cm NORMAL
              </text>

              {/* Water Level Area & Line */}
              <path d={areaPoints} fill="url(#waterAreaGradient)" />
              <path d={linePoints} fill="none" stroke="#16a34a" strokeWidth="2.5" />

              {/* Interactive Crosshair & Hover Tooltip */}
              {hoveredIndex !== null && visibleReadings[hoveredIndex] ? (
                (() => {
                  const r = visibleReadings[hoveredIndex];
                  const x = getXCoord(hoveredIndex, visibleReadings.length);
                  const y = getYCoord(r.water_level_cm ?? 0);
                  return (
                    <g className="hover-crosshair-group">
                      <line
                        x1={x}
                        y1={PADDING.top}
                        x2={x}
                        y2={PADDING.top + GRAPH_HEIGHT}
                        stroke="#16a34a"
                        strokeWidth="1"
                        strokeDasharray="3 3"
                      />
                      <circle cx={x} cy={y} r="5" fill="#16a34a" stroke="#fff" strokeWidth="2" />
                    </g>
                  );
                })()
              ) : null}

              {/* Invisible interactive vertical slice triggers */}
              {visibleReadings.map((_, i) => {
                const x = getXCoord(i, visibleReadings.length);
                const step = GRAPH_WIDTH / Math.max(1, visibleReadings.length - 1);
                return (
                  <rect
                    key={i}
                    x={x - step / 2}
                    y={PADDING.top}
                    width={step}
                    height={GRAPH_HEIGHT}
                    fill="transparent"
                    onMouseEnter={() => setHoveredIndex(i)}
                    style={{ cursor: "crosshair" }}
                  />
                );
              })}

              {/* X-axis date milestones */}
              {visibleReadings.length > 0 ? (
                <>
                  <text
                    x={PADDING.left}
                    y={SVG_HEIGHT - 12}
                    fontSize="10"
                    fill="#64748b"
                    fontFamily="monospace"
                  >
                    {formatDate(visibleReadings[0].recorded_at)}
                  </text>
                  <text
                    x={SVG_WIDTH - PADDING.right}
                    y={SVG_HEIGHT - 12}
                    textAnchor="end"
                    fontSize="10"
                    fill="#64748b"
                    fontFamily="monospace"
                  >
                    {formatDate(visibleReadings[visibleReadings.length - 1].recorded_at)}
                  </text>
                </>
              ) : null}
            </svg>
          )}
        </div>

        {/* Live Hover Inspector Badge */}
        {activeReading ? (
          <div className="graph-inspector-card">
            <div className="inspector-item">
              <span className="inspector-label">TIMESTAMP:</span>
              <span className="inspector-value">{formatDate(activeReading.recorded_at)}</span>
            </div>
            <div className="inspector-item">
              <span className="inspector-label">WATER LEVEL:</span>
              <span className="inspector-value val-strong">
                {activeReading.water_level_cm != null ? `${activeReading.water_level_cm.toFixed(1)} cm` : "—"}
              </span>
            </div>
            <div className="inspector-item">
              <span className="inspector-label">RAINFALL:</span>
              <span className="inspector-value">
                {activeReading.rainfall_mm != null ? `${activeReading.rainfall_mm} mm` : "0.0 mm"}
              </span>
            </div>
            <div className="inspector-item">
              <span className="inspector-label">SOIL MOISTURE:</span>
              <span className="inspector-value">
                {activeReading.soil_moisture_pct != null ? `${activeReading.soil_moisture_pct}%` : "—"}
              </span>
            </div>
          </div>
        ) : null}
      </div>

      {/* Historical Data Log Table */}
      <div className="eoc-panel">
        <div className="eoc-panel-header">
          <div>
            <span className="panel-kicker">TELEMETRY ARCHIVE</span>
            <h3>Visible Readings Log ({visibleReadings.length} records)</h3>
          </div>
        </div>

        <div className="table-responsive" style={{ maxHeight: "360px" }}>
          <table className="eoc-table">
            <thead>
              <tr>
                <th>Record ID</th>
                <th>Recorded Timestamp</th>
                <th>Water Level (cm)</th>
                <th>Precipitation (mm)</th>
                <th>Soil Saturation (%)</th>
                <th>Status Assessment</th>
              </tr>
            </thead>
            <tbody>
              {visibleReadings.slice(-50).reverse().map((r) => {
                const val = r.water_level_cm ?? 0;
                const status = val >= 180 ? "DANGER" : val >= 140 ? "ALERT" : "NORMAL";
                return (
                  <tr key={r.id}>
                    <td><code>#{r.id}</code></td>
                    <td>{formatDate(r.recorded_at)}</td>
                    <td>
                      <strong>{val.toFixed(1)} cm</strong>
                    </td>
                    <td>{r.rainfall_mm ?? 0} mm</td>
                    <td>{r.soil_moisture_pct ?? 0}%</td>
                    <td>
                      <span
                        className={`badge ${
                          status === "DANGER"
                            ? "badge-risk-high"
                            : status === "ALERT"
                            ? "badge-risk-moderate"
                            : "badge-risk-low"
                        } badge-sm`}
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
      </div>
    </div>
  );
};
