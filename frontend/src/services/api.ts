const API_BASE =
  (import.meta.env.VITE_API_BASE_URL as string | undefined) ??
  "http://localhost:8000/api";

export type Role = "admin" | "rescue_coordinator" | "viewer";

export interface SessionUser {
  username: string;
  role: Role;
}

export interface Indicator {
  code: string;
  name_en: string;
  name_sn: string;
  category: string;
  meaning_en: string;
  meaning_sn: string;
  season: string;
}

export interface IksReport {
  id: number;
  source: "ussd" | "focal_person" | "whatsapp";
  confidence: number;
  reported_at: string;
  notes: string;
  location: { lat: number; lng: number };
  indicator: Indicator;
}

export interface Reading {
  id: number;
  device_id: string;
  water_level_cm: number | null;
  rainfall_mm: number | null;
  soil_moisture_pct: number | null;
  recorded_at: string;
  location: { lat: number; lng: number };
}

export interface ReviewPacket {
  device_id: string;
  readings: Reading[];
  gated_decision: {
    status: string;
    risk_level: string | null;
    confidence: number | null;
    explanation: string;
  };
  lightgbm: {
    probability: number;
    risk_level: string;
    explanation: string;
    explanations: { feature: string; shap: number }[];
  } | null;
  threshold_baseline: { risk_level: string | null; explanation: string };
  persistence_baseline: { risk_level: string | null; explanation: string };
  iks_corroboration: {
    priority: "raised" | "noted" | "none";
    report_count: number;
    reason: string;
    indicators: string[];
  };
}

export interface AlertRecord {
  id: number;
  device_id: string;
  status: string;
  risk_level: string;
  message_shona: string;
  message_english: string;
  message_sent: string;
  recipient_phone: string;
  approval_reason: string;
  queued_at: string | null;
  approved_at: string | null;
  sent_at: string | null;
}

function authHeaders(token: string | null): HeadersInit {
  return token
    ? { Authorization: `Bearer ${token}`, "Content-Type": "application/json" }
    : { "Content-Type": "application/json" };
}

async function request<T>(path: string, token: string | null, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers: { ...authHeaders(token), ...(init?.headers ?? {}) },
  });
  const text = await response.text();
  const body = text ? JSON.parse(text) : null;
  if (!response.ok) {
    const detail = body?.detail || body?.indicator_code?.[0] || response.statusText;
    throw new Error(typeof detail === "string" ? detail : "Request failed");
  }
  return body as T;
}

export const api = {
  async login(username: string, password: string) {
    const tokens = await request<{ access: string }>("/auth/login/", null, {
      method: "POST",
      body: JSON.stringify({ username, password }),
    });
    const me = await request<SessionUser>("/auth/me/", tokens.access);
    return { token: tokens.access, user: me };
  },
  review(token: string, deviceId: string) {
    return request<ReviewPacket>(`/forecasting/review/${encodeURIComponent(deviceId)}/`, token);
  },
  latestReadings(token: string) {
    return request<Reading[]>("/sensors/readings/latest/", token);
  },
  alerts(token: string, deviceId: string) {
    return request<{ results: AlertRecord[] }>(
      `/alerts/?device_id=${encodeURIComponent(deviceId)}`,
      token,
    );
  },
  queueAlert(token: string, deviceId: string) {
    return request<AlertRecord[] | { detail: string; alerts: AlertRecord[] }>(
      `/alerts/trigger/${encodeURIComponent(deviceId)}/`,
      token,
      { method: "POST", body: "{}" },
    );
  },
  decide(token: string, alertId: number, action: "approve" | "reject", reason: string) {
    return request<AlertRecord>(`/alerts/${alertId}/${action}/`, token, {
      method: "POST",
      body: JSON.stringify({ reason }),
    });
  },
  indicators(token: string) {
    return request<Indicator[]>("/iks/indicators/", token);
  },
  reports(token: string) {
    return request<IksReport[]>("/iks/reports/", token);
  },
  createReport(
    token: string,
    payload: {
      indicator_code: string;
      confidence: number;
      location: { lat: number; lng: number };
      notes: string;
    },
  ) {
    return request<IksReport>("/iks/reports/", token, {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },
  async ussd(text: string, phoneNumber: string) {
    const response = await fetch(`${API_BASE}/iks/ussd/`, {
      method: "POST",
      headers: { "Content-Type": "application/x-www-form-urlencoded" },
      body: new URLSearchParams({ text, phoneNumber }),
    });
    return response.text();
  },
  async whatsapp(phone: string, text: string) {
    const response = await fetch(`${API_BASE}/iks/whatsapp/`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ from: phone, text }),
    });
    const body = (await response.json()) as {
      detail?: string;
      replies?: { reply: string; saved: boolean }[];
    };
    if (!response.ok) {
      throw new Error(body.replies?.[0]?.reply || body.detail || "WhatsApp report was not saved");
    }
    return { replies: body.replies ?? [] };
  },
};
