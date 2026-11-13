import {
  CartesianGrid,
  ComposedChart,
  Line,
  ReferenceArea,
  ResponsiveContainer,
  Scatter,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { Reading } from "../../types";
import { useMediaQuery } from "../../hooks/useMediaQuery";
import {
  AXIS_TICK,
  ChartPoint,
  bucketPoints,
  toChartPoints,
} from "./chartData";

function RainDiamond({
  cx,
  cy,
  payload,
}: {
  cx?: number;
  cy?: number;
  payload?: { rainMark?: number | null };
}) {
  if (payload?.rainMark == null || cx == null || cy == null) return <g />;
  const size = 5;
  return (
    <polygon
      points={`${cx},${cy - size} ${cx + size},${cy} ${cx},${cy + size} ${cx - size},${cy}`}
      fill="#0369a1"
    />
  );
}

function formatTemp(value: number | null) {
  return value == null ? "—" : `${value.toFixed(1)} °C`;
}

function formatHumidity(value: number | null) {
  return value == null ? "—" : `${Math.round(value)}%`;
}

function rainLabel(value: boolean | null) {
  if (value === true) return "Wet";
  if (value === false) return "Dry";
  return "—";
}

function WeatherTooltip({
  active,
  payload,
}: {
  active?: boolean;
  payload?: ReadonlyArray<{ payload?: ChartPoint }>;
}) {
  if (!active || !payload?.length) return null;
  const point = payload[0].payload;
  if (!point) return null;
  return (
    <div className="chart-tooltip" role="status">
      <p className="chart-tooltip-time">{point.label}</p>
      <dl className="chart-tooltip-meta">
        <div>
          <dt>Temp</dt>
          <dd>{formatTemp(point.temperature)}</dd>
        </div>
        <div>
          <dt>Humidity</dt>
          <dd>{formatHumidity(point.humidity)}</dd>
        </div>
        <div>
          <dt>Rain plate</dt>
          <dd>{rainLabel(point.rainDetected)}</dd>
        </div>
      </dl>
    </div>
  );
}

function temperatureDomain(points: ChartPoint[]): [number, number] {
  const values = points
    .map((point) => point.temperature)
    .filter((value): value is number => value != null);
  if (!values.length) return [10, 40];
  const low = Math.min(...values);
  const high = Math.max(...values);
  const pad = Math.max(1, (high - low) * 0.2);
  return [Math.floor(low - pad), Math.ceil(high + pad)];
}

function wetBands(points: ChartPoint[]) {
  const gaps = points
    .slice(1)
    .map((point, index) => point.t - points[index].t)
    .filter((gap) => gap > 0);
  const pad = gaps.length
    ? Math.max(gaps.reduce((sum, gap) => sum + gap, 0) / gaps.length / 2, 10_000)
    : 20_000;
  const bands: { x1: number; x2: number }[] = [];
  let start: number | null = null;
  let end: number | null = null;
  const close = () => {
    if (start == null || end == null) return;
    bands.push(start === end ? { x1: start - pad, x2: end + pad } : { x1: start, x2: end });
    start = null;
    end = null;
  };
  for (const point of points) {
    if (point.rainDetected === true) {
      if (start == null) start = point.t;
      end = point.t;
    } else {
      close();
    }
  }
  close();
  return bands;
}

export function WeatherChart({ readings }: { readings: Reading[] }) {
  const wide = useMediaQuery("(min-width: 961px)");
  const points = bucketPoints(toChartPoints(readings), wide ? 160 : 72);
  if (points.length < 2) {
    return (
      <div className="empty-state chart-empty">
        <p>Need two readings for this chart.</p>
      </div>
    );
  }

  const tempCount = points.filter((point) => point.temperature != null).length;
  const humidityCount = points.filter((point) => point.humidity != null).length;
  const plotted = points.map((point) => ({
    ...point,
    rainMark: point.rainDetected === true ? 96 : null,
  }));
  const [tempMin, tempMax] = temperatureDomain(points);

  return (
    <div
      className="chart-frame"
      role="img"
      aria-label="Station weather: temperature, humidity, and rain plate"
    >
      <ResponsiveContainer width="100%" height="100%">
        <ComposedChart
          data={plotted}
          margin={{ top: 12, right: 8, left: 0, bottom: 0 }}
        >
          <CartesianGrid stroke="rgba(15, 60, 100, 0.08)" vertical={false} />
          {wetBands(points).map((band) => (
            <ReferenceArea
              key={`${band.x1}-${band.x2}`}
              xAxisId="time"
              x1={band.x1}
              x2={band.x2}
              yAxisId="humidity"
              y1={0}
              y2={100}
              fill="#38bdf8"
              fillOpacity={0.16}
              ifOverflow="hidden"
            />
          ))}
          <XAxis
            xAxisId="time"
            dataKey="t"
            type="number"
            domain={["dataMin", "dataMax"]}
            tickFormatter={(value: number) =>
              new Date(value).toLocaleTimeString("en-GB", {
                hour: "2-digit",
                minute: "2-digit",
                timeZone: "Africa/Harare",
              })
            }
            tick={AXIS_TICK}
            axisLine={false}
            tickLine={false}
            minTickGap={wide ? 48 : 28}
            dy={8}
          />
          <YAxis
            yAxisId="temp"
            domain={[tempMin, tempMax]}
            tick={AXIS_TICK}
            axisLine={false}
            tickLine={false}
            width={wide ? 42 : 32}
            tickFormatter={(value: number) => `${Math.round(value)}`}
          />
          <YAxis
            yAxisId="humidity"
            orientation="right"
            domain={[0, 100]}
            tick={AXIS_TICK}
            axisLine={false}
            tickLine={false}
            width={wide ? 42 : 34}
            tickFormatter={(value: number) => `${value}%`}
          />
          <Tooltip
            content={<WeatherTooltip />}
            cursor={{ stroke: "rgba(15, 118, 110, 0.45)", strokeWidth: 1.25 }}
            wrapperStyle={{ outline: "none" }}
          />
          <Line
            xAxisId="time"
            yAxisId="temp"
            type="linear"
            dataKey="temperature"
            name="Temperature"
            stroke="#c2410c"
            strokeWidth={2.4}
            dot={tempCount === 1 ? { r: 4, fill: "#c2410c", stroke: "#ffffff", strokeWidth: 2 } : false}
            activeDot={{ r: 5, stroke: "#ffffff", strokeWidth: 2, fill: "#c2410c" }}
            connectNulls={false}
            isAnimationActive={false}
          />
          <Line
            xAxisId="time"
            yAxisId="humidity"
            type="linear"
            dataKey="humidity"
            name="Humidity"
            stroke="#0f766e"
            strokeWidth={2.4}
            dot={
              humidityCount === 1
                ? { r: 4, fill: "#0f766e", stroke: "#ffffff", strokeWidth: 2 }
                : false
            }
            activeDot={{ r: 5, stroke: "#ffffff", strokeWidth: 2, fill: "#0f766e" }}
            connectNulls={false}
            isAnimationActive={false}
          />
          <Scatter
            xAxisId="time"
            yAxisId="humidity"
            dataKey="rainMark"
            name="Rain plate wet"
            fill="#0369a1"
            shape={<RainDiamond />}
            legendType="diamond"
            isAnimationActive={false}
          />
        </ComposedChart>
      </ResponsiveContainer>
    </div>
  );
}
