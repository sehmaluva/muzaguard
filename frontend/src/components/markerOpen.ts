/** A map marker opens that station's water-level history on click, Enter, or Space. */
export function markerOpensOverview(input: { type: "click" | "keydown"; key?: string }): boolean {
  if (input.type === "click") return true;
  return input.key === "Enter" || input.key === " " || input.key === "Spacebar";
}

export function overviewTarget(deviceId: string) {
  return { deviceId, screen: "hydrology" as const };
}
