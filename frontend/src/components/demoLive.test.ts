import assert from "node:assert/strict";
import test from "node:test";
import { lineIsRising, recentChartReadings } from "./charts/chartWindow.ts";
import { markerOpensOverview, overviewTarget } from "./markerOpen.ts";

test("a rising pour is a rising chart line over the last 15 minutes", () => {
  const latest = Date.parse("2026-11-09T22:00:00Z");
  const readings = [6, 11, 16, 22].map((level, index) => ({
    recorded_at: new Date(latest - (3 - index) * 30_000).toISOString(),
    water_level_cm: level,
  }));
  readings.unshift({
    recorded_at: new Date(latest - 40 * 60_000).toISOString(),
    water_level_cm: 4,
  });
  const windowed = recentChartReadings(readings, 15);
  assert.deepEqual(windowed.map((reading) => reading.water_level_cm), [6, 11, 16, 22]);
  assert.equal(lineIsRising(windowed.map((reading) => reading.water_level_cm)), true);
});

test("a marker click or Enter or Space opens that station water level history", () => {
  assert.equal(markerOpensOverview({ type: "click" }), true);
  assert.equal(markerOpensOverview({ type: "keydown", key: "Enter" }), true);
  assert.equal(markerOpensOverview({ type: "keydown", key: " " }), true);
  assert.equal(markerOpensOverview({ type: "keydown", key: "Tab" }), false);
  assert.deepEqual(overviewTarget("ESP32-STATION-01"), {
    deviceId: "ESP32-STATION-01",
    screen: "hydrology",
  });
});
