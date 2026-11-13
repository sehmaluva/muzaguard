import {
  AlertDeliveryRecord,
  AlertRecord,
  AlertRecipientRecord,
  IksCorroboration,
  IksReport,
  Indicator,
  MonitoringNodeSummary,
  MonitoringOverview,
  Reading,
  ReviewPacket,
  SessionUser,
  SystemHealthResponse,
} from "../types";
import {
  clearStoredSession,
  loadStoredSession,
  notifySessionExpired,
  saveStoredSession,
  updateStoredToken,
} from "./authStorage";

export * from "../types";
export * from "./authStorage";

const configuredBase = (import.meta.env.VITE_API_BASE_URL as string | undefined)?.trim();
const API_BASE = (configuredBase ? configuredBase : "http://localhost:8000/api").replace(/\/+$/, "");

/** WebSocket for live readings, on the same host as the HTTP API. */
export function readingsWebSocketUrl(token: string): string {
  let httpOrigin: string;
  if (/^https?:\/\//i.test(API_BASE)) {
    httpOrigin = API_BASE.replace(/\/api\/?$/i, "");
  } else if (typeof window !== "undefined") {
    httpOrigin = window.location.origin;
  } else {
    httpOrigin = "http://localhost:8000";
  }
  const wsOrigin = httpOrigin.replace(/^http/i, "ws");
  const url = new URL("/ws/readings/", wsOrigin.endsWith("/") ? wsOrigin : `${wsOrigin}/`);
  if (token) url.searchParams.set("token", token);
  return url.toString();
}

function authHeaders(token: string | null): HeadersInit {
  const headers: Record<string, string> = {
    Accept: "application/json",
    "Content-Type": "application/json",
  };
  if (token) headers.Authorization = `Bearer ${token}`;
  return headers;
}

let activeRefreshPromise: Promise<string | null> | null = null;

async function attemptTokenRefresh(): Promise<string | null> {
  if (activeRefreshPromise) {
    return activeRefreshPromise;
  }

  const { refreshToken } = loadStoredSession();
  if (!refreshToken) {
    return null;
  }

  activeRefreshPromise = (async () => {
    try {
      const response = await fetch(`${API_BASE}/auth/refresh/`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ refresh: refreshToken }),
      });

      if (!response.ok) {
        notifySessionExpired();
        return null;
      }

      const body = (await response.json()) as { access: string };
      updateStoredToken(body.access);
      return body.access;
    } catch {
      return null;
    } finally {
      activeRefreshPromise = null;
    }
  })();

  return activeRefreshPromise;
}

function isHtmlResponse(response: Response, trimmed: string): boolean {
  return (
    response.headers.get("content-type")?.includes("text/html") ||
    trimmed.startsWith("<!DOCTYPE") ||
    trimmed.startsWith("<!doctype") ||
    trimmed.startsWith("<html")
  );
}

async function readJson<T>(path: string, response: Response): Promise<T> {
  const text = await response.text();
  const trimmed = text.trim();
  if (isHtmlResponse(response, trimmed)) {
    throw new Error(
      `API endpoint ${path} returned HTML instead of JSON (HTTP ${response.status}). Ensure the gateway or backend is properly routed.`
    );
  }

  let body: any = null;
  try {
    body = trimmed ? JSON.parse(trimmed) : null;
  } catch {
    body = trimmed;
  }

  if (!response.ok) {
    let detail: string | null = body?.detail || body?.message || null;
    if (!detail && body && typeof body === "object" && !Array.isArray(body)) {
      const fieldErrors = Object.entries(body)
        .map(([field, errs]) => {
          const msg = Array.isArray(errs) ? errs.join(", ") : String(errs);
          return `${field}: ${msg}`;
        })
        .filter(Boolean);
      if (fieldErrors.length > 0) {
        detail = fieldErrors.join(" | ");
      }
    } else if (Array.isArray(body)) {
      detail = body.join(", ");
    }
    const finalMsg =
      detail ||
      (response.statusText ? `Error ${response.status}: ${response.statusText}` : "Request failed");
    throw new Error(finalMsg);
  }
  return body as T;
}

async function request<T>(path: string, token: string | null, init?: RequestInit): Promise<T> {
  const currentToken = token ?? loadStoredSession().token;
  const response = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers: { ...authHeaders(currentToken), ...(init?.headers ?? {}) },
  });

  if (response.status === 401 && path !== "/auth/login/" && path !== "/auth/refresh/") {
    const freshToken = await attemptTokenRefresh();
    if (freshToken) {
      const retryResponse = await fetch(`${API_BASE}${path}`, {
        ...init,
        headers: { ...authHeaders(freshToken), ...(init?.headers ?? {}) },
      });
      if (retryResponse.ok) {
        return readJson<T>(path, retryResponse);
      }
    }
  }

  return readJson<T>(path, response);
}

export const api = {
  async login(
    username: string,
    password: string
  ): Promise<{ token: string; refreshToken: string; user: SessionUser }> {
    const tokens = await request<{ access: string; refresh: string }>("/auth/login/", null, {
      method: "POST",
      body: JSON.stringify({ username, password }),
    });
    const me = await request<SessionUser>("/auth/me/", tokens.access);
    saveStoredSession(tokens.access, tokens.refresh, me);
    return { token: tokens.access, refreshToken: tokens.refresh, user: me };
  },

  me(token?: string | null): Promise<SessionUser> {
    return request<SessionUser>("/auth/me/", token ?? null);
  },

  async logout(): Promise<void> {
    const { refreshToken } = loadStoredSession();
    if (refreshToken) {
      try {
        await fetch(`${API_BASE}/auth/logout/`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ refresh: refreshToken }),
        });
      } catch {
        // Best effort logout
      }
    }
    clearStoredSession();
  },

  review(token: string, deviceId: string): Promise<ReviewPacket> {
    return request<ReviewPacket>(`/forecasting/review/${encodeURIComponent(deviceId)}/`, token);
  },

  latestReadings(token: string): Promise<Reading[]> {
    return request<Reading[]>("/sensors/readings/latest/", token);
  },

  monitoringNodes(token: string): Promise<MonitoringOverview> {
    return request<MonitoringOverview>("/monitoring/nodes/", token);
  },

  createMonitoringNode(
    token: string,
    body: {
      device_id: string;
      name?: string;
      village?: string;
      ward?: string;
      is_simulated?: boolean;
      indoor_demo?: boolean;
      demo_height_cm?: number;
      demo_watch_cm?: number;
      demo_danger_cm?: number;
      demo_rate_window_minutes?: number;
      provision_node_key?: boolean;
    }
  ): Promise<{ node: MonitoringNodeSummary; node_key?: string; node_key_notice?: string }> {
    return request(`/monitoring/nodes/`, token, {
      method: "POST",
      body: JSON.stringify(body),
    });
  },

  smsChannels(token: string): Promise<{
    primary_provider: "twilio" | "africastalking" | string;
    secondary_enabled: boolean;
    twilio_configured: boolean;
    trial_note: string;
  }> {
    return request("/alerts/sms-channels/", token);
  },

  saveSmsChannels(
    token: string,
    body: { primary_provider: string; secondary_enabled: boolean }
  ): Promise<{
    primary_provider: string;
    secondary_enabled: boolean;
    twilio_configured: boolean;
    trial_note: string;
  }> {
    return request("/alerts/sms-channels/", token, {
      method: "PATCH",
      body: JSON.stringify(body),
    });
  },

  dutyContacts(token: string): Promise<Array<{ id: number; ward: string; slot: string; name: string; phone_masked: string; is_active: boolean }>> {
    return request("/alerts/duty-contacts/", token);
  },

  saveDutyContact(
    token: string,
    body: { ward: string; slot: "duty" | "backup"; name: string; phone_number: string }
  ): Promise<{ id: number; ward: string; slot: string; name: string; phone_masked: string; is_active: boolean }> {
    return request("/alerts/duty-contacts/", token, {
      method: "POST",
      body: JSON.stringify(body),
    });
  },

  updateMonitoringNode(
    token: string,
    deviceId: string,
    body: {
      name?: string;
      ward?: string;
      village?: string;
      indoor_demo?: boolean;
      demo_height_cm?: number;
      demo_watch_cm?: number;
      demo_danger_cm?: number;
      demo_rate_window_minutes?: number;
    }
  ): Promise<MonitoringNodeSummary> {
    return request<MonitoringNodeSummary>(`/monitoring/nodes/${encodeURIComponent(deviceId)}/`, token, {
      method: "PATCH",
      body: JSON.stringify(body),
    });
  },

  readingsHistory(
    token: string,
    deviceId: string,
    pageSize = 300,
    since?: string,
    maxPoints?: number
  ): Promise<{ results: Reading[]; count: number }> {
    let url = `/sensors/readings/?device_id=${encodeURIComponent(deviceId)}&page_size=${pageSize}`;
    if (since) url += `&since=${encodeURIComponent(since)}`;
    if (maxPoints != null) url += `&max_points=${encodeURIComponent(String(maxPoints))}`;
    return request<{ results: Reading[]; count: number }>(url, token);
  },

  alerts(token: string, deviceId?: string): Promise<{ results: AlertRecord[]; count?: number }> {
    const query = deviceId ? `?device_id=${encodeURIComponent(deviceId)}` : "";
    return request<{ results: AlertRecord[]; count?: number }>(`/alerts/${query}`, token);
  },

  allClear(token: string, deviceId: string): Promise<{ device_id: string; status: string; cleared_at: string }> {
    return request(`/alerts/all-clear/${encodeURIComponent(deviceId)}/`, token, {
      method: "POST",
      body: "{}",
    });
  },

  queueAlert(
    token: string,
    deviceId: string
  ): Promise<AlertRecord[] | { detail: string; alerts: AlertRecord[] }> {
    return request<AlertRecord[] | { detail: string; alerts: AlertRecord[] }>(
      `/alerts/trigger/${encodeURIComponent(deviceId)}/`,
      token,
      { method: "POST", body: "{}" }
    );
  },

  decide(
    token: string,
    alertId: number,
    action: "approve" | "reject",
    reason: string,
    messages?: { message_english?: string; message_shona?: string }
  ): Promise<AlertRecord> {
    return request<AlertRecord>(`/alerts/${alertId}/${action}/`, token, {
      method: "POST",
      body: JSON.stringify({ reason, ...messages }),
    });
  },

  updateAlert(
    token: string,
    alertId: number,
    data: { message_english?: string; message_shona?: string; message_sent?: string }
  ): Promise<AlertRecord> {
    return request<AlertRecord>(`/alerts/${alertId}/`, token, {
      method: "PATCH",
      body: JSON.stringify(data),
    });
  },

  broadcast(
    token: string,
    data: {
      device_id?: string;
      alert_id?: number;
      reason: string;
      message_english?: string;
      message_shona?: string;
    }
  ): Promise<{
    status: string;
    device_id: string;
    dispatched_count: number;
    detail: string;
    alert: AlertRecord;
  }> {
    return request("/alerts/broadcast/", token, {
      method: "POST",
      body: JSON.stringify(data),
    });
  },

  async getAlertDeliveries(
    token: string | null,
    alertId: number,
    status?: string,
    search?: string
  ): Promise<AlertDeliveryRecord[]> {
    const params = new URLSearchParams();
    if (status && status !== "all") params.set("status", status);
    if (search) params.set("search", search);
    const query = params.toString() ? `?${params.toString()}` : "";
    return request<AlertDeliveryRecord[]>(`/alerts/${alertId}/deliveries/${query}`, token);
  },

  async retryFailedAlert(
    token: string | null,
    alertId: number
  ): Promise<{
    status: string;
    retried_success: number;
    retried_fail: number;
    detail: string;
    alert: AlertRecord;
  }> {
    return request(`/alerts/${alertId}/retry-failed/`, token, {
      method: "POST",
      body: "{}",
    });
  },

  indicators(token: string): Promise<Indicator[]> {
    return request<Indicator[]>("/iks/indicators/", token);
  },

  reports(token: string): Promise<IksReport[]> {
    return request<IksReport[]>("/iks/reports/", token);
  },

  unreadIksCount(token: string): Promise<{ unread_count: number }> {
    return request<{ unread_count: number }>("/iks/reports/unread-count/", token);
  },

  acknowledgeAlert(token: string, alertId: number): Promise<AlertRecord> {
    return request<AlertRecord>(`/alerts/${alertId}/acknowledge/`, token, {
      method: "POST",
      body: "{}",
    });
  },

  markReportRead(token: string, reportId: number): Promise<IksReport> {
    return request<IksReport>(`/iks/reports/${reportId}/read/`, token, {
      method: "POST",
      body: "{}",
    });
  },

  async fetchMediaObjectUrl(token: string | null, path: string): Promise<string> {
    const load = async (authToken: string | null) =>
      fetch(`${API_BASE}${path}`, {
        headers: authToken ? { Authorization: `Bearer ${authToken}` } : {},
      });
    let response = await load(token ?? loadStoredSession().token);
    if (response.status === 401) {
      const freshToken = await attemptTokenRefresh();
      if (freshToken) response = await load(freshToken);
    }
    if (!response.ok) {
      throw new Error("Could not load the attachment.");
    }
    const blob = await response.blob();
    return URL.createObjectURL(blob);
  },

  corroboration(token: string): Promise<IksCorroboration> {
    return request<IksCorroboration>("/iks/corroboration/", token);
  },

  createReport(
    token: string,
    payload: {
      indicator_code: string;
      confidence: number;
      location: { lat: number; lng: number };
      notes: string;
      media_type?: string;
      media_url?: string;
      media_caption?: string;
    }
  ): Promise<IksReport> {
    return request<IksReport>("/iks/reports/", token, {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  async ussd(text: string, phoneNumber: string): Promise<string> {
    const response = await fetch(`${API_BASE}/iks/ussd/`, {
      method: "POST",
      headers: { "Content-Type": "application/x-www-form-urlencoded" },
      body: new URLSearchParams({ text, phoneNumber }),
    });
    return response.text();
  },

  async whatsapp(
    phone: string,
    text: string,
    media?: { type: "image" | "audio"; url: string; caption?: string }
  ): Promise<{ replies: { reply: string; saved: boolean; report?: IksReport }[] }> {
    const payload: Record<string, unknown> = { from: phone, text };
    if (media) {
      payload.media_type = media.type;
      payload.media_url = media.url;
      if (media.caption) payload.media_caption = media.caption;
    }
    const response = await fetch(`${API_BASE}/iks/whatsapp/`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const body = (await response.json()) as {
      detail?: string;
      replies?: { reply: string; saved: boolean; report?: IksReport }[];
    };
    if (!response.ok) {
      throw new Error(body.replies?.[0]?.reply || body.detail || "WhatsApp report was not processed");
    }
    return { replies: body.replies ?? [] };
  },

  async testWhatsAppSend(
    token: string | null,
    phone: string,
    message: string
  ): Promise<{ status: string; mode: string; phone: string; result?: Record<string, unknown>; error?: string }> {
    return request<{ status: string; mode: string; phone: string; result?: Record<string, unknown>; error?: string }>(
      "/alerts/test-whatsapp/",
      token,
      {
        method: "POST",
        body: JSON.stringify({ phone, message }),
      }
    );
  },

  async inboundSms(
    from: string,
    text: string
  ): Promise<{ status: string; action: string; phone: string; reply: string }> {
    const response = await fetch(`${API_BASE}/alerts/sms/incoming/`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ from, text }),
    });
    const body = await response.json();
    if (!response.ok) {
      throw new Error(body.detail || "Inbound SMS failed to process");
    }
    return body;
  },

  async getRecipients(
    token?: string | null,
    filters?: {
      role?: string;
      is_active?: boolean;
      channel?: string;
      registered_via?: string;
      search?: string;
      ward?: string;
      registration_status?: string;
      community_role?: string;
    }
  ): Promise<AlertRecipientRecord[]> {
    const params = new URLSearchParams();
    if (filters?.role) params.set("role", filters.role);
    if (filters?.is_active !== undefined) params.set("is_active", String(filters.is_active));
    if (filters?.channel) params.set("channel", filters.channel);
    if (filters?.registered_via) params.set("registered_via", filters.registered_via);
    if (filters?.search) params.set("search", filters.search);
    if (filters?.ward) params.set("ward", filters.ward);
    if (filters?.registration_status) params.set("registration_status", filters.registration_status);
    if (filters?.community_role) params.set("community_role", filters.community_role);
    const query = params.toString() ? `?${params.toString()}` : "";
    return request<AlertRecipientRecord[]>(`/alerts/recipients/${query}`, token ?? null);
  },

  async updateRecipientPhone(
    token: string | null,
    id: number,
    phoneNumber: string
  ): Promise<AlertRecipientRecord> {
    return request<AlertRecipientRecord>(`/alerts/recipients/${id}/phone/`, token, {
      method: "POST",
      body: JSON.stringify({ phone_number: phoneNumber }),
    });
  },

  async createRecipient(
    token: string | null,
    data: {
      name: string;
      phone_number: string;
      role?: string;
      preferred_channel?: string;
      preferred_language?: string;
      ward?: string;
      village?: string;
      community_role?: string;
      registration_status?: string;
    }
  ): Promise<AlertRecipientRecord> {
    return request<AlertRecipientRecord>("/alerts/recipients/", token, {
      method: "POST",
      body: JSON.stringify(data),
    });
  },

  async updateRecipient(
    token: string | null,
    id: number,
    data: Partial<AlertRecipientRecord>
  ): Promise<AlertRecipientRecord> {
    return request<AlertRecipientRecord>(`/alerts/recipients/${id}/`, token, {
      method: "PATCH",
      body: JSON.stringify(data),
    });
  },

  async deleteRecipient(
    token: string | null,
    id: number,
    purge = false
  ): Promise<void> {
    const query = purge ? "?purge=true" : "";
    await request<void>(`/alerts/recipients/${id}/${query}`, token, {
      method: "DELETE",
    });
  },

  async getUsers(token?: string | null): Promise<SessionUser[]> {
    return request<SessionUser[]>("/auth/users/", token ?? null);
  },

  async createUser(
    token: string | null,
    data: {
      username: string;
      password?: string;
      role?: string;
      email?: string;
      first_name?: string;
      last_name?: string;
      is_active?: boolean;
    }
  ): Promise<SessionUser> {
    return request<SessionUser>("/auth/users/", token, {
      method: "POST",
      body: JSON.stringify(data),
    });
  },

  async updateUser(
    token: string | null,
    lookup: number | string,
    data: Partial<SessionUser> & { password?: string }
  ): Promise<SessionUser> {
    return request<SessionUser>(`/auth/users/${encodeURIComponent(String(lookup))}/`, token, {
      method: "PATCH",
      body: JSON.stringify(data),
    });
  },

  async deleteUser(
    token: string | null,
    lookup: number | string,
    purge = false
  ): Promise<void> {
    const query = purge ? "?purge=true" : "";
    await request<void>(`/auth/users/${encodeURIComponent(String(lookup))}/${query}`, token, {
      method: "DELETE",
    });
  },

  async health(): Promise<SystemHealthResponse> {
    const response = await fetch(`${API_BASE}/health/`);
    if (!response.ok && response.status !== 503) {
      throw new Error(`Health check returned status ${response.status}`);
    }
    return response.json();
  },
};
