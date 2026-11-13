export type Role = "admin" | "rescue_coordinator" | "viewer";

export interface SessionUser {
  id?: number;
  username: string;
  role: Role;
  email?: string;
  first_name?: string;
  last_name?: string;
  is_staff?: boolean;
  is_superuser?: boolean;
  is_active?: boolean;
}

export interface Indicator {
  group_en?: string;
  group_sn?: string;
  source_citation?: string;
  source_url?: string;
  translation_draft?: boolean;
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

export interface IksMediaFile {
  id: number;
  kind: "image" | "audio" | string;
  content_type: string;
  size: number;
  filename?: string;
  url: string;
}

export interface IksReport {
  language?: "en" | "sn" | string;
  group?: string;
  id: number;
  indicator: Indicator | null;
  matched_indicators?: Indicator[];
  classification?: "classified" | "unclassified" | string;
  source: IksSource;
  ward?: string;
  location: { lat: number; lng: number };
  reported_at: string;
  submitted_at?: string | null;
  audio_review?: string;
  created_at?: string;
  effect?: ReportEffect;
  confidence: number;
  media_type: MediaType;
  media_url?: string;
  media_caption?: string;
  media_mime_type?: string;
  media_files?: IksMediaFile[];
  notes: string;
  raw_message?: string;
  reporter_phone_masked?: string;
  reporter_phone_protected?: boolean;
  recorded_by?: number | null;
  read_at?: string | null;
  read_by?: number | null;
}

export interface Reading {
  id: number;
  device_id: string;
  water_level_cm: number | null;
  rainfall_mm: number | null;
  rain_detected?: boolean | null;
  buzzer_active?: boolean | null;
  soil_moisture_pct: number | null;
  temperature_c?: number | null;
  humidity_pct?: number | null;
  battery_voltage?: number | null;
  data_quality_flags?: {
    gps_fix?: boolean;
    satellites?: number;
    rain_detected?: boolean;
    buzzer_active?: boolean;
    water_level_valid?: boolean;
    rainfall_valid?: boolean;
    soil_moisture_valid?: boolean;
    [key: string]: any;
  };
  recorded_at: string;
  location: { lat: number; lng: number } | null;
  gps_status?: "fix" | "stale" | "no_fix" | "unspecified" | string;
  gps_fix_at?: string | null;
  gps_satellite_count?: number | null;
  is_simulated?: boolean;
}

export interface ShapExplanation {
  feature: string;
  shap: number;
}

export interface BaselineAssessment {
  risk_level: string | null;
  explanation: string;
}

export interface ReportEffectReason {
  code: string;
  text: string;
}

export interface ReportEffectHistory {
  device_id: string;
  evaluated_at: string;
  sensor_level: string | null;
  resulting_level: string | null;
  step_applied: boolean;
  rule?: string;
  rule_note?: string;
}

export interface ReportEffect {
  current_eligibility: "counts" | "does_not_count" | string;
  summary: string;
  blocking_reasons: ReportEffectReason[];
  notes: ReportEffectReason[];
  historical: ReportEffectHistory[];
  window_hours: number;
  min_reporters: number;
  min_confidence: number;
}

export interface IksCorroboration {
  priority: "raised" | "noted" | "none";
  report_count: number;
  strong_report_count?: number;
  qualifying_report_count?: number;
  qualifying_reporter_count?: number;
  support_count?: number;
  risk_adjusted?: boolean;
  window_hours?: number;
  min_reports?: number;
  min_confidence?: number;
  reason: string;
  indicators: string[];
  report_ids?: number[];
  qualifying_report_ids?: number[];
}

export interface GatedDecision {
  status: "rate_of_rise" | "unknown" | string;
  risk_level: "normal" | "moderate" | "high" | "low" | null;
  sensor_risk_level?: "normal" | "moderate" | "high" | null;
  confidence: number | null;
  explanation: string;
  rate_cm_per_min?: number | null;
  window_minutes?: number | null;
  corroboration_status?: "raised" | "noted" | "none";
  corroboration_applied?: boolean;
  corroboration_reason?: string;
  contributing_report_ids?: number[];
  rise_cause?: string;
  rise_cause_indicative?: boolean;
  reading_received_at?: string | null;
}

export interface ThreeCheckItem {
  met: boolean;
  detail: string;
  band?: string;
}

export interface ThreeCheckDecision {
  rule: string;
  device_id?: string;
  level: "normal" | "watch" | "warning" | "emergency" | string;
  flood_season: boolean;
  confidence: "raised" | "ordinary" | string;
  automatic_action: string;
  summary: string;
  checks: {
    water_level: ThreeCheckItem;
    rising_trend: ThreeCheckItem;
    trusted_iks: ThreeCheckItem;
  };
}

export interface ReviewPacket {
  device_id: string;
  readings: Reading[];
  gated_decision: GatedDecision;
  three_check?: ThreeCheckDecision;
  threshold_baseline: BaselineAssessment;
  persistence_baseline: BaselineAssessment;
  iks_corroboration: IksCorroboration;
}

export interface AlertDeliveryRecord {
  id: number;
  alert_id: number;
  recipient_phone: string;
  recipient_name: string;
  channel: "sms" | "whatsapp" | string;
  language: "en" | "sn" | string;
  message_text: string;
  status: "sent" | "failed" | "pending" | string;
  sandbox_message_id?: string | null;
  error_message?: string;
  sent_at?: string | null;
  created_at: string;
}

export interface AlertRecord {
  id: number;
  device_id: string;
  status: "pending" | "sent" | "failed" | "acknowledged" | "rejected" | "escalated" | string;
  risk_level: "low" | "moderate" | "high" | string;
  channel?: "sms" | "whatsapp" | "ussd" | string;
  forecast_status?: string;
  confidence?: number | null;
  explanation?: string;
  message_shona: string;
  message_english: string;
  message_sent: string;
  recipient_phone?: string;
  approval_reason: string;
  sandbox_message_id?: string | null;
  queued_at: string | null;
  approved_at: string | null;
  sent_at: string | null;
  acknowledged_at?: string | null;
  rejected_at?: string | null;
  created_at?: string;
  attention_status?: string;
  attention_acknowledged_at?: string | null;
  attention_escalated_at?: string | null;
  routing_note?: string;
  total_recipients?: number;
  succeeded_count?: number;
  failed_count?: number;
}

export interface GatewayHealthInfo {
  name: string;
  status: "operational" | "ready" | "streaming" | "standby" | "error" | string;
  mode?: "live" | "mock" | string;
  configured?: boolean;
  username?: string;
  phone_number_id?: string;
  api_version?: string;
  error?: string | null;
  total_readings?: number;
  latest_device_id?: string | null;
  latest_recorded_at?: string | null;
  inbound_sms_endpoint?: string;
  ussd_endpoint?: string;
  webhook_endpoint?: string;
  [key: string]: any;
}

export interface SystemHealthResponse {
  status: "healthy" | "degraded" | "unhealthy" | string;
  timestamp: string;
  environment: string;
  database: {
    status: "connected" | "disconnected" | string;
    engine: string;
    latency_ms?: number | null;
    error?: string | null;
  };
  gateways: {
    africastalking?: GatewayHealthInfo;
    whatsapp?: GatewayHealthInfo;
    twilio?: GatewayHealthInfo;
    sensors?: GatewayHealthInfo;
    [key: string]: GatewayHealthInfo | undefined;
  };
}
export interface AlertRecipientRecord {
  id: number;
  name: string;
  phone_number: string;
  role: "primary" | "secondary" | "community" | string;
  preferred_channel: "sms" | "whatsapp" | "both" | string;
  preferred_language: "en" | "sn" | string;
  registered_via: "ussd" | "sms" | "whatsapp" | "web" | string;
  ward?: string;
  village: string;
  community_role?: string;
  iks_banned?: boolean;
  registration_status?: "in_progress" | "complete" | string;
  registration_step?: string;
  consent_at?: string | null;
  is_active: boolean;
  created_at?: string;
  updated_at?: string;
}

export interface NodeGps {
  status: "fix" | "stale" | "no_fix" | "unspecified" | "none" | string;
  lat: number | null;
  lng: number | null;
  fix_at: string | null;
  satellites: number | null;
  from_reading_at: string | null;
  is_last_known: boolean;
  label: string;
}

export interface MapPoint {
  lat: number;
  lng: number;
  kind: string;
  label: string;
}

export interface MonitoringNodeSummary {
  device_id: string;
  name: string;
  ward: string;
  ward_label: string;
  village: string;
  is_simulated: boolean;
  indoor_demo?: boolean;
  demo_height_cm?: number;
  demo_watch_cm?: number;
  demo_danger_cm?: number;
  demo_rate_window_minutes?: number;
  has_node_key: boolean;
  hardware_note: string;
  association: "unassigned" | "ward" | "simulated" | string;
  association_note: string;
  contact: "reporting" | "stale" | "silent" | string;
  alert_level: "normal" | "moderate" | "high" | null;
  alert_state: "alert" | "none" | string;
  decision_status: string;
  rate_cm_per_min: number | null;
  decision_explanation: string;
  corroboration_status: string;
  corroboration_reason: string;
  water_level_cm: number | null;
  last_reading_at: string | null;
  reading_age_minutes: number | null;
  gps: NodeGps;
  map_point: MapPoint | null;
}

export interface MonitoringOverview {
  counts: {
    reporting: number;
    stale: number;
    alert: number;
    silent: number;
    simulated: number;
  };
  stale_after_minutes: number;
  project_site?: { ward: string; label: string };
  nodes: MonitoringNodeSummary[];
}

export type NavScreen =
  | "situation"
  | "hydrology"
  | "nodes"
  | "forecast"
  | "iks"
  | "alerts"
  | "community"
  | "channels";
