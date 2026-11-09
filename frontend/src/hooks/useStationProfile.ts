import { useEffect, useState } from "react";
import { api } from "../services/api";
import { MonitoringNodeSummary } from "../types";

export function useStationProfile(token: string, deviceId: string) {
  const [node, setNode] = useState<MonitoringNodeSummary | null>(null);

  useEffect(() => {
    let cancelled = false;
    if (!token || !deviceId) {
      setNode(null);
      return;
    }
    api
      .monitoringNodes(token)
      .then((body) => {
        if (cancelled) return;
        setNode(body.nodes.find((item) => item.device_id === deviceId) ?? null);
      })
      .catch(() => {
        if (!cancelled) setNode(null);
      });
    return () => {
      cancelled = true;
    };
  }, [token, deviceId]);

  return node;
}
