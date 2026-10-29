interface ProbabilityGaugeProps {
  probability: number;
  riskLevel?: string | null;
}

function strokeFor(riskLevel?: string | null) {
  if (riskLevel === "high") return "#dc2626";
  if (riskLevel === "moderate" || riskLevel === "elevated" || riskLevel === "watch") return "#d97706";
  return "#0284c7";
}

export function ProbabilityGauge({ probability, riskLevel }: ProbabilityGaugeProps) {
  const pct = Math.max(0, Math.min(1, probability));
  const radius = 74;
  const circumference = 2 * Math.PI * radius;
  const dash = circumference * pct;
  const color = strokeFor(riskLevel);

  return (
    <div className="gauge" aria-label={`Forecast probability ${Math.round(pct * 100)} percent`}>
      <svg viewBox="0 0 180 180" className="gauge-svg">
        <circle className="gauge-track" cx="90" cy="90" r={radius} />
        <circle
          className="gauge-value"
          cx="90"
          cy="90"
          r={radius}
          stroke={color}
          strokeDasharray={`${dash} ${circumference - dash}`}
        />
      </svg>
      <div className="gauge-readout">
        <span className="gauge-value-text">{Math.round(pct * 100)}%</span>
        <span className="gauge-caption">{(riskLevel || "monitoring").replace(/_/g, " ")}</span>
      </div>
    </div>
  );
}
