import {
  Area,
  CartesianGrid,
  ComposedChart,
  Label,
  ReferenceArea,
  ReferenceLine,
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
  LevelScale,
  bucketPoints,
  levelCeiling,
  levelTicks,
  toChartPoints,
} from "./chartData";

interface HydroChartProps {
  readings: Reading[];
  onActive?: (reading: Reading | null) => void;
  scale?: LevelScale;
}

function HydroTooltip({
  active,
  payload,
  danger,
  watch,
}: {
  active?: boolean;
  payload?: ReadonlyArray<{ payload?: ChartPoint }>;
  danger: number;
  watch: number;
}) {
  if (!active || !payload?.length) return null;
  const point = payload[0].payload;
  if (!point) return null;
  const level = point.level;
  const tone =
    level == null
      ? "normal"
      : level >= danger
        ? "danger"
        : level >= watch
          ? "watch"
          : "normal";
  return (
    <div className="chart-tooltip" role="status">
      <p className="chart-tooltip-time">{point.label}</p>
      <p className={`chart-tooltip-level tone-${tone}`}>
        {level == null ? "—" : `${level.toFixed(1)} cm`}
      </p>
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

export function HydroChart({ readings, onActive, scale }: HydroChartProps) {
  const wide = useMediaQuery("(min-width: 961px)");
  const points = bucketPoints(toChartPoints(readings), wide ? 420 : 180);
  const peak = points.reduce(
    (max, point) => Math.max(max, point.level ?? 0),
    0,
  );
  const yMax = scale
    ? Math.max(scale.ceiling, Math.ceil(peak / scale.step) * scale.step)
    : levelCeiling(points);
  const watch = scale?.watch ?? 140;
  const danger = scale?.danger ?? 180;
  const watchLabel = scale?.watchLabel ?? "Watch 140 cm";
  const dangerLabel = scale?.dangerLabel ?? "Danger 180 cm";
  const showTypical = scale ? scale.showTypical : true;
  const step = scale?.step ?? 40;
  const readingByTime = new Map(
    readings.map((reading) => [
      new Date(reading.recorded_at).getTime(),
      reading,
    ]),
  );

  const levelCount = points.filter((point) => point.level != null).length;
  if (levelCount < 1) {
    return (
      <div className="empty-state chart-empty">
        <p>
          {readings.length
            ? "No water level in this window. A missed echo is not drawn as zero."
            : "Not enough readings in this window to draw the river profile."}
        </p>
      </div>
    );
  }

  return (
    <div
      className="chart-frame chart-frame--hero"
      role="img"
      aria-label="River water level over time"
    >
      <ResponsiveContainer width="100%" height="100%">
        <ComposedChart
          data={points}
          margin={{ top: 28, right: wide ? 24 : 8, left: 0, bottom: 0 }}
          onMouseMove={(state) => {
            const point = state?.activePayload?.[0]?.payload as
              | ChartPoint
              | undefined;
            if (!point || !onActive) return;
            onActive(readingByTime.get(point.t) ?? null);
          }}
          onMouseLeave={() => onActive?.(null)}
        >
          <defs>
            <linearGradient id="riverFill" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor="#0284c7" stopOpacity={0.45} />
              <stop offset="55%" stopColor="#38bdf8" stopOpacity={0.16} />
              <stop offset="100%" stopColor="#38bdf8" stopOpacity={0.02} />
            </linearGradient>
            <linearGradient id="riverStroke" x1="0" y1="0" x2="1" y2="0">
              <stop offset="0%" stopColor="#0369a1" />
              <stop offset="100%" stopColor="#38bdf8" />
            </linearGradient>
          </defs>
          <CartesianGrid stroke="rgba(15, 60, 100, 0.08)" vertical={false} />
          <ReferenceArea
            y1={danger}
            y2={yMax}
            fill="#dc2626"
            fillOpacity={0.09}
          />
          <ReferenceArea
            y1={watch}
            y2={danger}
            fill="#d97706"
            fillOpacity={0.09}
          />
          <ReferenceLine
            y={danger}
            stroke="#dc2626"
            strokeDasharray="5 5"
            strokeWidth={1.25}
          >
            <Label
              value={dangerLabel}
              position="insideTopLeft"
              fill="#b91c1c"
              fontSize={12}
              fontWeight={700}
            />
          </ReferenceLine>
          <ReferenceLine
            y={watch}
            stroke="#d97706"
            strokeDasharray="5 5"
            strokeWidth={1.25}
          >
            <Label
              value={watchLabel}
              position="insideTopLeft"
              fill="#b45309"
              fontSize={12}
              fontWeight={700}
            />
          </ReferenceLine>
          {showTypical ? (
            <ReferenceLine
              y={80}
              stroke="#0284c7"
              strokeDasharray="2 6"
              strokeWidth={1}
            >
              <Label
                value="Typical 80 cm"
                position="insideBottomLeft"
                fill="#0369a1"
                fontSize={12}
              />
            </ReferenceLine>
          ) : null}
          <XAxis
            dataKey={scale ? "t" : "label"}
            type={scale ? "number" : "category"}
            domain={scale ? ["dataMin", "dataMax"] : undefined}
            tickFormatter={
              scale
                ? (value: number) =>
                    new Date(value).toLocaleTimeString("en-GB", {
                      hour: "2-digit",
                      minute: "2-digit",
                      second: "2-digit",
                      timeZone: "Africa/Harare",
                    })
                : undefined
            }
            tick={AXIS_TICK}
            axisLine={false}
            tickLine={false}
            minTickGap={wide ? 48 : 28}
            dy={8}
          />
          <YAxis
            domain={[0, yMax]}
            ticks={levelTicks(yMax, step)}
            tick={AXIS_TICK}
            axisLine={false}
            tickLine={false}
            width={wide ? 46 : 36}
            allowDecimals={false}
          />
          <Tooltip
            content={(props) => (
              <HydroTooltip {...props} danger={danger} watch={watch} />
            )}
            cursor={{ stroke: "rgba(2, 132, 199, 0.55)", strokeWidth: 1.25 }}
            wrapperStyle={{ outline: "none", zIndex: 5 }}
          />
          <Area
            type="monotone"
            dataKey="level"
            name="Water level"
            stroke="url(#riverStroke)"
            strokeWidth={2.75}
            fill="url(#riverFill)"
            connectNulls={false}
            dot={
              points.filter((point) => point.level != null).length === 1
                ? { r: 5, stroke: "#ffffff", strokeWidth: 2, fill: "#0369a1" }
                : false
            }
            activeDot={{
              r: 5,
              stroke: "#ffffff",
              strokeWidth: 2,
              fill: "#0369a1",
            }}
            isAnimationActive={false}
          />
        </ComposedChart>
      </ResponsiveContainer>
    </div>
  );
}
