import {
  AlertRecord,
  AlertRecipientRecord,
  IksCorroboration,
  IksReport,
  Indicator,
  Reading,
  ReviewPacket,
  SessionUser,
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

const API_BASE =
  (import.meta.env.VITE_API_BASE_URL as string | undefined) ??
  "http://localhost:8000/api";

function authHeaders(token: string | null): HeadersInit {
  return token
    ? { Authorization: `Bearer ${token}`, "Content-Type": "application/json" }
    : { "Content-Type": "application/json" };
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
      const retryText = await retryResponse.text();
      const retryBody = retryText ? JSON.parse(retryText) : null;
      if (retryResponse.ok) {
        return retryBody as T;
      }
    }
  }

  const text = await response.text();
  const body = text ? JSON.parse(text) : null;
  if (!response.ok) {
    const detail =
      body?.detail ||
      body?.message ||
      (Array.isArray(body?.indicator_code) ? body.indicator_code[0] : null) ||
      response.statusText;
    throw new Error(typeof detail === "string" ? detail : "Request failed");
  }
  return body as T;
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

  readingsHistory(
    token: string,
    deviceId: string,
    pageSize = 300,
    since?: string
  ): Promise<{ results: Reading[]; count: number }> {
    let url = `/sensors/readings/?device_id=${encodeURIComponent(deviceId)}&page_size=${pageSize}`;
    if (since) url += `&since=${encodeURIComponent(since)}`;
    return request<{ results: Reading[]; count: number }>(url, token);
  },

  alerts(token: string, deviceId?: string): Promise<{ results: AlertRecord[]; count?: number }> {
    const query = deviceId ? `?device_id=${encodeURIComponent(deviceId)}` : "";
    return request<{ results: AlertRecord[]; count?: number }>(`/alerts/${query}`, token);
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

  decide(token: string, alertId: number, action: "approve" | "reject", reason: string): Promise<AlertRecord> {
    return request<AlertRecord>(`/alerts/${alertId}/${action}/`, token, {
      method: "POST",
      body: JSON.stringify({ reason }),
    });
  },

  indicators(token: string): Promise<Indicator[]> {
    return request<Indicator[]>("/iks/indicators/", token);
  },

  reports(token: string): Promise<IksReport[]> {
    return request<IksReport[]>("/iks/reports/", token);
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

  async getRecipients(role?: string, isActive?: boolean): Promise<AlertRecipientRecord[]> {
    const params = new URLSearchParams();
    if (role) params.set("role", role);
    if (isActive !== undefined) params.set("is_active", String(isActive));
    const query = params.toString() ? `?${params.toString()}` : "";
    return request<AlertRecipientRecord[]>(`/alerts/recipients/${query}`, null);
  },
};
