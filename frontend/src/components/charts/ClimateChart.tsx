import {
  Bar,
  CartesianGrid,
  ComposedChart,
  Line,
  ResponsiveContainer,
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

function ClimateTooltip({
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
          <dt>Rain</dt>
          <dd>{point.rain == null ? "—" : `${point.rain.toFixed(1)} mm`}</dd>
        </div>
        <div>
          <dt>Soil</dt>
          <dd>{point.soil == null ? "—" : `${point.soil.toFixed(0)}%`}</dd>
        </div>
      </dl>
    </div>
  );
}

export function ClimateChart({ readings }: { readings: Reading[] }) {
  const wide = useMediaQuery("(min-width: 961px)");
  const points = bucketPoints(toChartPoints(readings), wide ? 160 : 72);
  if (points.length < 2) {
    return (
      <div className="empty-state chart-empty">
        <p>Rainfall and soil moisture will appear once two readings are in.</p>
      </div>
    );
  }

  return (
    <div
      className="chart-frame"
      role="img"
      aria-label="Rainfall and soil moisture"
    >
      <ResponsiveContainer width="100%" height="100%">
        <ComposedChart
          data={points}
          margin={{ top: 12, right: 8, left: 0, bottom: 0 }}
        >
          <CartesianGrid stroke="rgba(15, 60, 100, 0.08)" vertical={false} />
          <XAxis
            dataKey="label"
            tick={AXIS_TICK}
            axisLine={false}
            tickLine={false}
            minTickGap={36}
            dy={8}
          />
          <YAxis
            yAxisId="rain"
            tick={AXIS_TICK}
            axisLine={false}
            tickLine={false}
            width={wide ? 42 : 32}
            tickFormatter={(value: number) => `${Math.round(value)}`}
          />
          <YAxis
            yAxisId="soil"
            orientation="right"
            domain={[0, 100]}
            tick={AXIS_TICK}
            axisLine={false}
            tickLine={false}
            width={wide ? 36 : 28}
            tickFormatter={(value: number) => `${value}%`}
          />
          <Tooltip
            content={<ClimateTooltip />}
            cursor={{ fill: "rgba(2, 132, 199, 0.08)" }}
            wrapperStyle={{ outline: "none" }}
          />
          <Bar
            yAxisId="rain"
            dataKey="rain"
            name="Rainfall"
            fill="#38bdf8"
            radius={[5, 5, 0, 0]}
            maxBarSize={wide ? 16 : 10}
            animationDuration={700}
          />
          <Line
            yAxisId="soil"
            type="monotone"
            dataKey="soil"
            name="Soil moisture"
            stroke="#b45309"
            strokeWidth={2.4}
            dot={false}
            connectNulls
            animationDuration={700}
          />
        </ComposedChart>
      </ResponsiveContainer>
    </div>
  );
}
