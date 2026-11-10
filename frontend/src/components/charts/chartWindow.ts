export const LIVE_CHART_MINUTES = 15;

/** Points from the latest reading back through `minutes`. The x-axis follows this slice. */
export function recentChartReadings<T extends { recorded_at: string }>(readings: T[], minutes: number): T[] {
  if (!readings.length) return readings;
  const latest = readings.reduce(
    (max, reading) => Math.max(max, new Date(reading.recorded_at).getTime()),
    0,
  );
  const cutoff = latest - minutes * 60_000;
  return readings.filter((reading) => new Date(reading.recorded_at).getTime() >= cutoff);
}

/** True when the numeric levels move upward from the first sample to the last. */
export function lineIsRising(levels: Array<number | null | undefined>): boolean {
  const numbers = levels.filter((value): value is number => typeof value === "number");
  if (numbers.length < 2) return false;
  return numbers.every((value, index) => index === 0 || value >= numbers[index - 1])
    && numbers[numbers.length - 1] > numbers[0];
}
