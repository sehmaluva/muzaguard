export type Role = "admin" | "rescue_coordinator" | "viewer";

export interface SessionUser {
  username: string;
  role: Role;
}

export interface Indicator {
  code: string;
  name_en: string;
  name_sn: string;
  category: "insects" | "plants" | "animals" | "weather" | "cosmological" | string;
  meaning_en: string;
  meaning_sn: string;
  season: string;
  active?: boolean;
}

export type IksSource = "ussd" | "focal_person" | "whatsapp";
export type MediaType = "none" | "image" | "audio";

export interface IksReport {
  id: number;
  indicator: Indicator;
  source: IksSource;
  location: { lat: number; lng: number };
  reported_at: string;
  confidence: number;
  media_type: MediaType;
  media_url?: string;
  media_caption?: string;
  media_mime_type?: string;
  notes: string;
  raw_message?: string;
  reporter_phone_hash?: string;
  recorded_by?: number | null;
  created_at?: string;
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

export interface ShapExplanation {
  feature: string;
  shap: number;
}

export interface LightGbmExplanation {
  probability: number;
  risk_level: string;
  explanation: string;
  explanations: ShapExplanation[];
}

export interface BaselineAssessment {
  risk_level: string | null;
  explanation: string;
}

export interface IksCorroboration {
  priority: "raised" | "noted" | "none";
  report_count: number;
  strong_report_count?: number;
  window_hours?: number;
  reason: string;
  indicators: string[];
}

export interface GatedDecision {
  status: "ml_prediction" | "fallback" | "unknown" | string;
  risk_level: "low" | "moderate" | "high" | null;
  confidence: number | null;
  explanation: string;
}

export interface ReviewPacket {
  device_id: string;
  readings: Reading[];
  gated_decision: GatedDecision;
  lightgbm: LightGbmExplanation | null;
  threshold_baseline: BaselineAssessment;
  persistence_baseline: BaselineAssessment;
  iks_corroboration: IksCorroboration;
}

export interface AlertRecord {
  id: number;
  device_id: string;
  status: "pending" | "sent" | "failed" | "acknowledged" | "rejected" | "escalated" | string;
  risk_level: "low" | "moderate" | "high" | string;
  forecast_status?: string;
  confidence?: number | null;
  explanation?: string;
  message_shona: string;
  message_english: string;
  message_sent: string;
  recipient_phone: string;
  approval_reason: string;
  sandbox_message_id?: string | null;
  queued_at: string | null;
  approved_at: string | null;
  sent_at: string | null;
  acknowledged_at?: string | null;
  rejected_at?: string | null;
  created_at?: string;
}

export interface AlertRecipientRecord {
  id: number;
  name: string;
  phone_number: string;
  role: "primary" | "secondary" | "community" | string;
  preferred_channel: "sms" | "whatsapp" | "both" | string;
  preferred_language: "sn" | "en" | "both" | string;
  registered_via: "ussd" | "sms" | "whatsapp" | "web" | string;
  village: string;
  is_active: boolean;
  created_at?: string;
  updated_at?: string;
}

export type NavScreen =
  | "situation"
  | "hydrology"
  | "forecast"
  | "iks"
  | "alerts"
  | "channels";
