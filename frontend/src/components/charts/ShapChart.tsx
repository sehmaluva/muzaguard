import { Bar, BarChart, CartesianGrid, Cell, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { ShapExplanation } from "../../types";
import { useMediaQuery } from "../../hooks/useMediaQuery";
import { AXIS_TICK } from "./chartData";

const LABELS: Record<string, string> = {
  water_level_cm: "River level",
  rainfall_mm: "Rainfall",
  rate_cm_per_min: "Rate of rise",
  soil_moisture_pct: "Soil moisture",
};

function ShapTooltip({
  active,
  payload,
}: {
  active?: boolean;
  payload?: Array<{ payload: { name: string; shap: number } }>;
}) {
  if (!active || !payload?.length) return null;
  const row = payload[0].payload;
  const sign = row.shap >= 0 ? "+" : "";
  return (
    <div className="chart-tooltip" role="status">
      <p className="chart-tooltip-time">{row.name}</p>
      <p className={`chart-tooltip-level ${row.shap >= 0 ? "tone-danger" : "tone-normal"}`}>
        {sign}
        {row.shap.toFixed(3)}
      </p>
      <p className="chart-tooltip-note">
        {row.shap >= 0 ? "Pushes flood probability up" : "Pulls flood probability down"}
      </p>
    </div>
  );
}

export function ShapChart({ explanations }: { explanations: ShapExplanation[] }) {
  const compact = useMediaQuery("(max-width: 640px)");
  const rows = explanations.map((item) => ({
    name: LABELS[item.feature] || item.feature.replace(/_/g, " "),
    shap: item.shap,
  }));
  const span = Math.max(...rows.map((row) => Math.abs(row.shap)), 0.05);
  const height = Math.max(220, rows.length * (compact ? 56 : 64) + 24);

  if (!rows.length) {
    return <p className="metric-muted">No feature attributions for this station yet.</p>;
  }

  return (
    <div className="chart-frame chart-frame--shap" style={{ height }} role="img" aria-label="SHAP feature attributions">
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={rows} layout="vertical" margin={{ top: 8, right: 16, left: 4, bottom: 8 }}>
          <CartesianGrid stroke="rgba(15, 42, 28, 0.08)" horizontal={false} />
          <XAxis
            type="number"
            domain={[-span * 1.2, span * 1.2]}
            tick={AXIS_TICK}
            axisLine={false}
            tickLine={false}
            tickFormatter={(value: number) => value.toFixed(2)}
          />
          <YAxis
            type="category"
            dataKey="name"
            width={compact ? 96 : 132}
            tick={{ ...AXIS_TICK, fontSize: compact ? 11 : 13 }}
            axisLine={false}
            tickLine={false}
          />
          <ReferenceLine x={0} stroke="#94a3b8" />
          <Tooltip content={<ShapTooltip />} cursor={{ fill: "rgba(15, 118, 110, 0.05)" }} wrapperStyle={{ outline: "none" }} />
          <Bar dataKey="shap" radius={[7, 7, 7, 7]} barSize={compact ? 16 : 20} animationDuration={650}>
            {rows.map((row) => (
              <Cell key={row.name} fill={row.shap >= 0 ? "#dc2626" : "#0f766e"} />
            ))}
          </Bar>
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}
