import { Reading } from "../../types";

export interface ChartPoint {
  t: number;
  label: string;
  level: number | null;
  rain: number | null;
  soil: number | null;
}

export function formatChartTime(iso?: string) {
  if (!iso) return "";
  return new Date(iso).toLocaleString("en-GB", {
    day: "2-digit",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export { LIVE_CHART_MINUTES, lineIsRising, recentChartReadings } from "./chartWindow";

export function toChartPoints(readings: Reading[]): ChartPoint[] {
  return readings.map((reading) => ({
    t: new Date(reading.recorded_at).getTime(),
    label: formatChartTime(reading.recorded_at),
    level: reading.water_level_cm,
    rain: reading.rainfall_mm,
    soil: reading.soil_moisture_pct,
  }));
}

export function bucketPoints(points: ChartPoint[], buckets: number): ChartPoint[] {
  if (points.length <= buckets) return points;
  const size = Math.ceil(points.length / buckets);
  const out: ChartPoint[] = [];
  for (let index = 0; index < points.length; index += size) {
    const slice = points.slice(index, index + size);
    const numbers = (key: "level" | "rain" | "soil") =>
      slice.map((point) => point[key]).filter((value): value is number => value != null);
    const mean = (key: "rain" | "soil") => {
      const values = numbers(key);
      if (!values.length) return null;
      return values.reduce((sum, value) => sum + value, 0) / values.length;
    };
    const levels = numbers("level");
    const last = slice[slice.length - 1];
    out.push({
      t: last.t,
      label: last.label,
      level: levels.length ? Math.max(...levels) : null,
      rain: mean("rain"),
      soil: mean("soil"),
    });
  }
  return out;
}

export function levelTicks(max: number, step = 5) {
  const ticks: number[] = [];
  for (let value = 0; value <= max + 0.001; value += step) ticks.push(value);
  return ticks;
}

export interface LevelScale {
  ceiling: number;
  watch: number;
  danger: number;
  watchLabel: string;
  dangerLabel: string;
  step: number;
}

/** Fixed station scale: level = 30 cm minus the sensor-to-water distance. */
export function chartScaleFor(): LevelScale {
  return {
    ceiling: 30,
    watch: 20,
    danger: 25,
    watchLabel: "Watch line: 10 cm to water",
    dangerLabel: "Danger line: 5 cm to water",
    step: 5,
  };
}

export const AXIS_TICK = {
  fill: "#5c7364",
  fontSize: 12,
  fontFamily: "Figtree, Segoe UI, sans-serif",
};
