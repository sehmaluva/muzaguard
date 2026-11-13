import { useEffect } from "react";
import { MapContainer, Marker, Popup, TileLayer, useMap } from "react-leaflet";
import L from "leaflet";
import type { MonitoringNodeSummary } from "../types";
import { markerOpensOverview } from "./markerOpen";
import "leaflet/dist/leaflet.css";

const TILE_URL = "https://tile.openstreetmap.org/{z}/{x}/{y}.png";
const TILE_ATTRIBUTION =
  '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors';

interface NodeMapProps {
  nodes: MonitoringNodeSummary[];
  selectedId: string;
  onSelect: (deviceId: string) => void;
  onOpen: (deviceId: string) => void;
  onTileError: () => void;
  onTileLoad: () => void;
  /** Changes when the map container is resized, so Leaflet measures it again. */
  layoutKey?: string | number | boolean;
}

function markerIcon(node: MonitoringNodeSummary, selected: boolean) {
  const alert = node.alert_state === "alert" ? node.alert_level : "";
  const tone = node.is_simulated
    ? "sim"
    : alert === "high"
      ? "high"
      : alert === "moderate"
        ? "moderate"
        : node.contact === "stale" || node.contact === "silent"
          ? "stale"
          : "reporting";
  const text = node.is_simulated
    ? "SIM"
    : alert === "high"
      ? "HIGH"
      : alert === "moderate"
        ? "MOD"
        : node.contact === "stale"
          ? "STALE"
          : node.contact === "silent"
            ? "OFF"
            : "OK";
  return L.divIcon({
    className: "node-div-icon",
    html: `<span class="node-marker-pin tone-${tone} ${selected ? "is-selected" : ""}">${text}</span>`,
    iconSize: [56, 28],
    iconAnchor: [28, 14],
  });
}

function FrameMap({ points }: { points: string }) {
  const map = useMap();
  useEffect(() => {
    const parsed = points ? (JSON.parse(points) as Array<[number, number]>) : [];
    if (parsed.length === 0) {
      map.setView([-17.8, 31.05], 6);
      return;
    }
    if (parsed.length === 1) {
      map.setView(parsed[0], 12);
      return;
    }
    map.fitBounds(parsed, { padding: [40, 40], maxZoom: 13 });
  }, [map, points]);
  return null;
}

function InvalidateOnLayout({ layoutKey }: { layoutKey?: string | number | boolean }) {
  const map = useMap();
  useEffect(() => {
    const frame = window.requestAnimationFrame(() => map.invalidateSize());
    return () => window.cancelAnimationFrame(frame);
  }, [map, layoutKey]);
  return null;
}

function PanToSelected({
  deviceId,
  lat,
  lng,
}: {
  deviceId: string;
  lat: number | null;
  lng: number | null;
}) {
  const map = useMap();
  useEffect(() => {
    if (lat == null || lng == null) return;
    map.panTo([lat, lng]);
  }, [map, deviceId, lat, lng]);
  return null;
}

export function NodeMap({
  nodes,
  selectedId,
  onSelect,
  onOpen,
  onTileError,
  onTileLoad,
  layoutKey,
}: NodeMapProps) {
  const plotted = nodes.filter((node) => node.map_point);
  const framePoints = JSON.stringify(plotted.map((node) => [node.map_point!.lat, node.map_point!.lng]));
  const selected = nodes.find((node) => node.device_id === selectedId) ?? null;

  return (
    <MapContainer
      center={[-17.8, 31.05]}
      zoom={6}
      className={`node-map ${layoutKey === "large" ? "is-enlarged" : ""}`}
      scrollWheelZoom
      keyboard
    >
      <TileLayer
        attribution={TILE_ATTRIBUTION}
        url={TILE_URL}
        eventHandlers={{ tileerror: onTileError, tileload: onTileLoad }}
      />
      <FrameMap points={framePoints} />
      <InvalidateOnLayout layoutKey={layoutKey} />
      <PanToSelected
        deviceId={selected?.device_id ?? ""}
        lat={selected?.map_point?.lat ?? null}
        lng={selected?.map_point?.lng ?? null}
      />
      {plotted.map((node) => (
        <Marker
          key={node.device_id}
          position={[node.map_point!.lat, node.map_point!.lng]}
          icon={markerIcon(node, node.device_id === selectedId)}
          title={`${node.is_simulated ? "Simulated. " : ""}${node.name}. ${node.map_point!.label}`}
          alt={`${node.name}. ${node.map_point!.label}`}
          keyboard
          eventHandlers={{
            click: (event) => {
              onSelect(node.device_id);
              if (markerOpensOverview({ type: "click" })) onOpen(node.device_id);
              event.originalEvent?.preventDefault?.();
            },
            keydown: (event) => {
              const key = event.originalEvent?.key;
              if (!markerOpensOverview({ type: "keydown", key })) return;
              onSelect(node.device_id);
              onOpen(node.device_id);
            },
          }}
        >
          <Popup>
            <strong>{node.name}</strong>
            {node.is_simulated ? <div>Simulated station</div> : null}
            <div>{node.map_point!.label}</div>
            <button type="button" onClick={() => onOpen(node.device_id)}>
              Water level history
            </button>
          </Popup>
        </Marker>
      ))}
    </MapContainer>
  );
}
