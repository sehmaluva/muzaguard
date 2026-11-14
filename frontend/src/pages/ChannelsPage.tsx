import React, { FormEvent, useCallback, useEffect, useState } from "react";
import {
  Activity,
  AlertCircle,
  Database,
  RefreshCw,
  Send,
} from "lucide-react";
import { api } from "../services/api";
import { SystemHealthResponse } from "../types";

interface ChannelsPageProps {
  onRefreshAll: () => Promise<void>;
  token?: string | null;
  isAdmin?: boolean;
}

function DutyContactsPanel({ token }: { token: string }) {
  const [dutyName, setDutyName] = useState("");
  const [dutyPhone, setDutyPhone] = useState("");
  const [backupName, setBackupName] = useState("");
  const [backupPhone, setBackupPhone] = useState("");
  const [dutySaved, setDutySaved] = useState("");
  const [backupSaved, setBackupSaved] = useState("");
  const [dutyError, setDutyError] = useState("");

  useEffect(() => {
    let cancelled = false;
    api.dutyContacts(token).then((rows) => {
      if (cancelled) return;
      const duty = rows.find((row) => row.slot === "duty" && row.is_active && row.ward === "ward_1");
      const backup = rows.find((row) => row.slot === "backup" && row.is_active && row.ward === "ward_1");
      setDutySaved(duty ? `${duty.name} · ${duty.phone_masked}` : "");
      setBackupSaved(backup ? `${backup.name} · ${backup.phone_masked}` : "");
    }).catch(() => {
      if (!cancelled) setDutyError("Duty contacts could not be loaded.");
    });
    return () => {
      cancelled = true;
    };
  }, [token]);

  const saveDuty = async (event: FormEvent) => {
    event.preventDefault();
    setDutyError("");
    try {
      if (dutyName.trim() && dutyPhone.trim()) {
        const saved = await api.saveDutyContact(token, {
          ward: "ward_1",
          slot: "duty",
          name: dutyName.trim(),
          phone_number: dutyPhone.trim(),
        });
        setDutySaved(`${saved.name} · ${saved.phone_masked}`);
        setDutyPhone("");
      }
      if (backupName.trim() && backupPhone.trim()) {
        const saved = await api.saveDutyContact(token, {
          ward: "ward_1",
          slot: "backup",
          name: backupName.trim(),
          phone_number: backupPhone.trim(),
        });
        setBackupSaved(`${saved.name} · ${saved.phone_masked}`);
        setBackupPhone("");
      }
    } catch (err) {
      setDutyError(err instanceof Error ? err.message : "The duty contact could not be saved.");
    }
  };

  return (
    <section className="eoc-panel duty-contacts-panel" aria-label="Duty contacts">
      <form className="nodes-setup-form" onSubmit={saveDuty}>
        <h3>Duty contacts</h3>
        <p className="nodes-note" title="Staff notice only. Not the public warning list. Blank rows stay unchanged.">
          Staff notice recipients (not public SMS).
        </p>
        <label>
          Duty name
          <input value={dutyName} onChange={(event) => setDutyName(event.target.value)} maxLength={150} />
        </label>
        <label>
          Duty phone
          <input value={dutyPhone} onChange={(event) => setDutyPhone(event.target.value)} autoComplete="off" inputMode="tel" />
        </label>
        <label>
          Backup name
          <input value={backupName} onChange={(event) => setBackupName(event.target.value)} maxLength={150} />
        </label>
        <label>
          Backup phone
          <input value={backupPhone} onChange={(event) => setBackupPhone(event.target.value)} autoComplete="off" inputMode="tel" />
        </label>
        <button type="submit" className="btn btn-secondary">Save duty contacts</button>
        {dutySaved ? <p>Duty on file: {dutySaved}</p> : <p>No duty contact on file.</p>}
        {backupSaved ? <p>Backup on file: {backupSaved}</p> : <p>No backup contact on file.</p>}
        {dutyError ? <p role="alert">{dutyError}</p> : null}
      </form>
    </section>
  );
}

export const ChannelsPage: React.FC<ChannelsPageProps> = ({ onRefreshAll, token, isAdmin = false }) => {
  // Live Gateway Health State
  const [health, setHealth] = useState<SystemHealthResponse | null>(null);
  const [healthLoading, setHealthLoading] = useState(false);
  const [healthError, setHealthError] = useState<string | null>(null);

  // WhatsApp Tester State
  const [waModeTab, setWaModeTab] = useState<"outbound" | "inbound">("outbound");
  const [waOutPhone, setWaOutPhone] = useState("+263771234567");
  const [waOutMsg, setWaOutMsg] = useState("🚨 MuzaGuard: River level notification. System operational.");
  const [waOutLoading, setWaOutLoading] = useState(false);
  const [waOutResponse, setWaOutResponse] = useState<string | null>(null);
  const [waOutSuccess, setWaOutSuccess] = useState<boolean | null>(null);

  const [waPhone, setWaPhone] = useState("+263771234567");
  const [waText, setWaText] = useState("menu");
  const [waMediaUrl, setWaMediaUrl] = useState("");
  const [waMediaType, setWaMediaType] = useState<"image" | "audio" | "none">("none");
  const [waLoading, setWaLoading] = useState(false);
  const [waResponse, setWaResponse] = useState<string | null>(null);

  // USSD Tester State
  const [ussdPhone, setUssdPhone] = useState("+263772000000");
  const [ussdInput, setUssdInput] = useState("");
  const [ussdLoading, setUssdLoading] = useState(false);
  const [ussdResponse, setUssdResponse] = useState<string | null>(null);

  // Inbound SMS Tester State
  const [smsPhone, setSmsPhone] = useState("+263773000111");
  const [smsText, setSmsText] = useState("REGISTER");
  const [smsLoading, setSmsLoading] = useState(false);
  const [smsResponse, setSmsResponse] = useState<string | null>(null);

  const fetchHealth = useCallback(async () => {
    setHealthLoading(true);
    setHealthError(null);
    try {
      const data = await api.health();
      setHealth(data);
    } catch (err) {
      setHealthError(err instanceof Error ? err.message : "Failed to retrieve gateway health");
    } finally {
      setHealthLoading(false);
    }
  }, []);

  useEffect(() => {
    void fetchHealth();
  }, [fetchHealth]);

  const handleSendOutboundWhatsApp = async (e: FormEvent) => {
    e.preventDefault();
    setWaOutLoading(true);
    setWaOutResponse(null);
    setWaOutSuccess(null);
    try {
      const res = await api.testWhatsAppSend(token ?? null, waOutPhone, waOutMsg);
      setWaOutResponse(JSON.stringify(res, null, 2));
      setWaOutSuccess(res.status === "success");
      void fetchHealth();
    } catch (err) {
      setWaOutSuccess(false);
      setWaOutResponse(err instanceof Error ? err.message : "Failed to dispatch WhatsApp");
    } finally {
      setWaOutLoading(false);
    }
  };

  const handleTestWhatsApp = async (e: FormEvent) => {
    e.preventDefault();
    setWaLoading(true);
    setWaResponse(null);
    try {
      const media =
        waMediaType !== "none" && waMediaUrl.trim()
          ? { type: waMediaType, url: waMediaUrl.trim() }
          : undefined;
      const res = await api.whatsapp(waPhone, waText, media);
      setWaResponse(JSON.stringify(res, null, 2));
      await onRefreshAll();
      void fetchHealth();
    } catch (err) {
      setWaResponse(err instanceof Error ? `Error: ${err.message}` : "Failed to post to WhatsApp webhook");
    } finally {
      setWaLoading(false);
    }
  };

  const handleTestUssd = async (e: FormEvent) => {
    e.preventDefault();
    setUssdLoading(true);
    setUssdResponse(null);
    try {
      const res = await api.ussd(ussdInput, ussdPhone);
      setUssdResponse(res);
      await onRefreshAll();
      void fetchHealth();
    } catch (err) {
      setUssdResponse(err instanceof Error ? `Error: ${err.message}` : "Failed to execute USSD step");
    } finally {
      setUssdLoading(false);
    }
  };

  const handleTestSms = async (e: FormEvent) => {
    e.preventDefault();
    setSmsLoading(true);
    setSmsResponse(null);
    try {
      const res = await api.inboundSms(smsPhone, smsText);
      setSmsResponse(JSON.stringify(res, null, 2));
      await onRefreshAll();
      void fetchHealth();
    } catch (err) {
      setSmsResponse(err instanceof Error ? `Error: ${err.message}` : "Failed to send inbound SMS");
    } finally {
      setSmsLoading(false);
    }
  };

  const atGateway = health?.gateways.africastalking;
  const waGateway = health?.gateways.whatsapp;
  const sensorGateway = health?.gateways.sensors;
  const dbHealth = health?.database;

  return (
    <div className="eoc-page">
      <header className="eoc-page-header">
        <div>
          <span className="eoc-eyebrow">CHANNELS</span>
          <h1 className="eoc-page-title">Gateways & health</h1>
        </div>
        <div className="eoc-header-controls">
          <div className="stat-pill-group">
            <span className={`stat-pill ${health?.status === "healthy" ? "pill-healthy" : ""}`}>
              <Activity size={13} style={{ color: health?.status === "healthy" ? "#16a34a" : "#ca8a04" }} />
              <span>Status: <strong>{(health?.status || "CHECKING").toUpperCase()}</strong></span>
            </span>
            {dbHealth?.latency_ms != null ? (
              <span className="stat-pill">
                <Database size={13} />
                <span>DB: <strong>{dbHealth.latency_ms}ms</strong></span>
              </span>
            ) : null}
          </div>
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            onClick={fetchHealth}
            disabled={healthLoading}
          >
            <RefreshCw size={13} className={healthLoading ? "spin" : ""} />
            <span>{healthLoading ? "Checking…" : "Health check"}</span>
          </button>
        </div>
      </header>

      {healthError ? (
        <div className="eoc-banner banner-danger" role="alert">
          <AlertCircle size={16} />
          <span>{healthError}</span>
        </div>
      ) : null}

      {/* Gateway Architecture & Health Status Table */}
      <div className="eoc-panel" style={{ marginBottom: "22px" }}>
        <div className="eoc-panel-header">
          <div>
            <span className="panel-kicker">INFRASTRUCTURE</span>
            <h3>Configured gateways</h3>
          </div>
        </div>

        <div className="table-responsive">
          <table className="eoc-table">
            <thead>
              <tr>
                <th>Service Name</th>
                <th>Provider / Mode</th>
                <th>Endpoint / Route</th>
                <th>Details</th>
                <th>Health Status</th>
              </tr>
            </thead>
            <tbody>
              {/* Meta WhatsApp */}
              <tr>
                <td>
                  <strong>WhatsApp</strong>
                </td>
                <td>
                  Meta Cloud API ({waGateway?.api_version || "v26.0"})
                  <span className={`badge badge-sm ${waGateway?.mode === "live" ? "badge-risk-low" : "badge-sms"}`} style={{ marginLeft: "8px" }}>
                    {waGateway?.mode ? waGateway.mode.toUpperCase() : "MOCK"}
                  </span>
                </td>
                <td>
                  <code>POST /api/iks/whatsapp/</code>
                </td>
                <td>
                  Phone Number ID: <code>{waGateway?.phone_number_id || "1277975865407246"}</code>
                  <br />
                  <span className="text-muted" style={{ fontSize: "0.76rem" }}>
                    Chat, media, and warning broadcasts
                  </span>
                </td>
                <td>
                  <span className="badge badge-risk-low">
                    {waGateway?.status ? waGateway.status.toUpperCase() : "OPERATIONAL"}
                  </span>
                </td>
              </tr>

              {/* Africa's Talking SMS */}
              <tr>
                <td>
                  <strong>Africa's Talking SMS</strong>
                </td>
                <td>
                  Africa's Talking SDK
                  <span className={`badge badge-sm ${atGateway?.mode === "live" ? "badge-risk-low" : "badge-sms"}`} style={{ marginLeft: "8px" }}>
                    {atGateway?.mode ? atGateway.mode.toUpperCase() : "MOCK"}
                  </span>
                </td>
                <td>
                  <code>POST /api/alerts/sms/incoming/</code>
                </td>
                <td>
                  Account: <code>{atGateway?.username || "sandbox"}</code> {atGateway?.sender_id ? `(Sender: ${atGateway.sender_id})` : ""}
                  <br />
                  <span className="text-muted" style={{ fontSize: "0.76rem" }}>
                    REGISTER / STOP and broadcast SMS
                  </span>
                </td>
                <td>
                  <span className="badge badge-risk-low">
                    {atGateway?.status ? atGateway.status.toUpperCase() : "OPERATIONAL"}
                  </span>
                </td>
              </tr>

              {/* USSD Callback */}
              <tr>
                <td>
                  <strong>USSD (*384#)</strong>
                </td>
                <td>Africa's Talking callback</td>
                <td>
                  <code>POST /api/iks/ussd/</code>
                </td>
                <td>
                  Menu for basic phones (*384#)
                  <br />
                  <span className="text-muted" style={{ fontSize: "0.76rem" }}>
                    Register, language, IKS report
                  </span>
                </td>
                <td>
                  <span className="badge badge-risk-low">OPERATIONAL</span>
                </td>
              </tr>

              {/* ESP32 River Sensors */}
              <tr>
                <td>
                  <strong>ESP32 sensors</strong>
                </td>
                <td>ESP32 DevKit V1</td>
                <td>
                  <code>POST /api/sensors/readings/</code>
                </td>
                <td>
                  Key: <code>{sensorGateway?.api_key_configured ? "Configured (X-Device-API-Key)" : "Pending"}</code>
                  <br />
                  <span className="text-muted" style={{ fontSize: "0.76rem" }}>
                    Level, rain, temp/humidity, GPS
                  </span>
                </td>
                <td>
                  <span className="badge badge-risk-low">
                    {sensorGateway?.status ? sensorGateway.status.toUpperCase() : "READY"}
                  </span>
                </td>
              </tr>

              {/* Database */}
              <tr>
                <td>
                  <strong>Database</strong>
                </td>
                <td>PostGIS</td>
                <td>
                  <code>localhost:5432 / Neon</code>
                </td>
                <td>
                  Engine: <code>{dbHealth?.engine || "django.contrib.gis.db.backends.postgis"}</code>
                  {dbHealth?.error ? (
                    <div style={{ color: "#ef4444", fontSize: "0.75rem", marginTop: "2px" }}>
                      DB offline or standby
                    </div>
                  ) : null}
                </td>
                <td>
                  <span className={`badge ${dbHealth?.status === "connected" ? "badge-risk-low" : "badge-risk-moderate"}`}>
                    {dbHealth?.status ? dbHealth.status.toUpperCase() : "STANDBY"}
                  </span>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>

      {/* Gateway Testing & Verification Tools */}
      <div className="eoc-analytics-grid">
        {/* Meta WhatsApp Tester */}
        <div className="eoc-panel">
          <div className="eoc-panel-header">
            <div>
              <span className="panel-kicker">WHATSAPP DIAGNOSTICS</span>
              <h3>WhatsApp</h3>
              <p className="text-muted">
                Send outbound or simulate inbound reports.
              </p>
            </div>
            <div style={{ display: "flex", gap: "6px", marginTop: "4px" }}>
              <button
                type="button"
                className={`btn btn-sm ${waModeTab === "outbound" ? "btn-primary" : "btn-secondary"}`}
                onClick={() => setWaModeTab("outbound")}
              >
                Outbound Send
              </button>
              <button
                type="button"
                className={`btn btn-sm ${waModeTab === "inbound" ? "btn-primary" : "btn-secondary"}`}
                onClick={() => setWaModeTab("inbound")}
              >
                Inbound Webhook
              </button>
            </div>
          </div>

          <div className="eoc-panel-body">
            {waModeTab === "outbound" ? (
              <div>
                <form onSubmit={handleSendOutboundWhatsApp} className="eoc-form-grid">
                  <div className="form-group full-width">
                    <label htmlFor="wa-out-phone">Recipient phone:</label>
                    <input
                      id="wa-out-phone"
                      type="text"
                      value={waOutPhone}
                      onChange={(e) => setWaOutPhone(e.target.value)}
                      placeholder="+263771234567"
                      className="eoc-input"
                      required
                    />
                    <span className="input-hint">Sandbox: number must be on Meta's recipient list.</span>
                  </div>

                  <div className="form-group full-width">
                    <label htmlFor="wa-out-msg">Message:</label>
                    <textarea
                      id="wa-out-msg"
                      rows={3}
                      value={waOutMsg}
                      onChange={(e) => setWaOutMsg(e.target.value)}
                      className="eoc-input"
                      required
                    />
                  </div>

                  <div className="form-actions full-width">
                    <button type="submit" className="btn btn-primary btn-sm" disabled={waOutLoading}>
                      <Send size={13} />
                      <span>{waOutLoading ? "Sending…" : "Send WhatsApp"}</span>
                    </button>
                  </div>
                </form>

                {waOutResponse ? (
                  <div className="terminal-box" style={{ marginTop: "14px" }}>
                    <div className="terminal-head" style={{ display: "flex", justifyContent: "space-between" }}>
                      <span>Response:</span>
                      <span className={`badge badge-sm ${waOutSuccess ? "badge-risk-low" : "badge-risk-high"}`}>
                        {waOutSuccess ? "SUCCESS" : "ERROR / NOTICE"}
                      </span>
                    </div>
                    <pre>{waOutResponse}</pre>
                    {!waOutSuccess && waOutResponse.includes("expired") ? (
                      <div style={{ marginTop: "8px", padding: "8px", background: "rgba(239, 68, 68, 0.15)", borderRadius: "4px", fontSize: "0.82rem", color: "#fca5a5" }}>
                        ⚠️ <strong>Token expired.</strong> Refresh in <a href="https://developers.facebook.com/apps" target="_blank" rel="noreferrer" style={{ color: "#60a5fa", textDecoration: "underline" }}>Meta Developer Dashboard</a> and update <code>WHATSAPP_ACCESS_TOKEN</code>.
                      </div>
                    ) : null}
                  </div>
                ) : null}
              </div>
            ) : (
              <div>
                <form onSubmit={handleTestWhatsApp} className="eoc-form-grid">
                  <div className="form-group full-width">
                    <label htmlFor="wa-phone">Sender phone:</label>
                    <input
                      id="wa-phone"
                      type="text"
                      value={waPhone}
                      onChange={(e) => setWaPhone(e.target.value)}
                      className="eoc-input"
                      required
                    />
                  </div>

                  <div className="form-group full-width">
                    <label htmlFor="wa-text">Message (e.g. menu, menyu, english, shona):</label>
                    <input
                      id="wa-text"
                      type="text"
                      value={waText}
                      onChange={(e) => setWaText(e.target.value)}
                      className="eoc-input"
                      required
                    />
                    <span className="input-hint">Keywords: menu | menyu | english | shona</span>
                  </div>

                  <div className="form-group">
                    <label htmlFor="wa-media-type">Media:</label>
                    <select
                      id="wa-media-type"
                      value={waMediaType}
                      onChange={(e) => setWaMediaType(e.target.value as "image" | "audio" | "none")}
                      className="eoc-select"
                    >
                      <option value="none">None</option>
                      <option value="image">Photo</option>
                      <option value="audio">Audio</option>
                    </select>
                  </div>

                  {waMediaType !== "none" ? (
                    <div className="form-group full-width">
                      <label htmlFor="wa-media-url">Media URL:</label>
                      <input
                        id="wa-media-url"
                        type="url"
                        value={waMediaUrl}
                        onChange={(e) => setWaMediaUrl(e.target.value)}
                        placeholder="https://example.com/river-photo.jpg"
                        className="eoc-input"
                      />
                    </div>
                  ) : null}

                  <div className="form-actions full-width">
                    <button type="submit" className="btn btn-secondary btn-sm" disabled={waLoading}>
                      <Send size={13} />
                      <span>{waLoading ? "Submitting…" : "Post webhook"}</span>
                    </button>
                  </div>
                </form>

                {waResponse ? (
                  <div className="terminal-box" style={{ marginTop: "14px" }}>
                    <span className="terminal-head">Webhook response:</span>
                    <pre>{waResponse}</pre>
                  </div>
                ) : null}
              </div>
            )}
          </div>
        </div>

        {/* USSD Callback Tester */}
        <div className="eoc-panel">
          <div className="eoc-panel-header">
            <div>
              <span className="panel-kicker">SESSION DIAGNOSTICS</span>
              <h3>USSD (*384#)</h3>
              <p className="text-muted">
                Simulate USSD session strings.
              </p>
            </div>
          </div>

          <div className="eoc-panel-body">
            <form onSubmit={handleTestUssd} className="eoc-form-grid">
              <div className="form-group full-width">
                <label htmlFor="ussd-phone">Phone:</label>
                <input
                  id="ussd-phone"
                  type="text"
                  value={ussdPhone}
                  onChange={(e) => setUssdPhone(e.target.value)}
                  className="eoc-input"
                  required
                />
              </div>

              <div className="form-group full-width">
                <label htmlFor="ussd-string">Session string:</label>
                <input
                  id="ussd-string"
                  type="text"
                  value={ussdInput}
                  onChange={(e) => setUssdInput(e.target.value)}
                  placeholder="Empty = root, or 1, 1*4, 1*4*1"
                  className="eoc-input"
                />
                <span className="input-hint">
                  Empty = language | <code>1</code> English | <code>2</code> ChiShona
                </span>
              </div>

              <div className="form-actions full-width">
                <button type="submit" className="btn btn-secondary btn-sm" disabled={ussdLoading}>
                  <Send size={13} />
                  <span>{ussdLoading ? "Sending…" : "Send USSD"}</span>
                </button>
              </div>
            </form>

            {ussdResponse ? (
              <div className="terminal-box" style={{ marginTop: "14px" }}>
                <span className="terminal-head">USSD output:</span>
                <pre>{ussdResponse}</pre>
              </div>
            ) : null}
          </div>
        </div>

        {/* Inbound SMS Tester */}
        <div className="eoc-panel">
          <div className="eoc-panel-header">
            <div>
              <span className="panel-kicker">TWO-WAY MESSAGING</span>
              <h3>Inbound SMS</h3>
              <p className="text-muted">
                Simulate inbound SMS webhooks.
              </p>
            </div>
          </div>

          <div className="eoc-panel-body">
            <form onSubmit={handleTestSms} className="eoc-form-grid">
              <div className="form-group full-width">
                <label htmlFor="sms-phone">Sender phone:</label>
                <input
                  id="sms-phone"
                  type="text"
                  value={smsPhone}
                  onChange={(e) => setSmsPhone(e.target.value)}
                  className="eoc-input"
                  required
                />
              </div>

              <div className="form-group full-width">
                <label htmlFor="sms-text">SMS text:</label>
                <input
                  id="sms-text"
                  type="text"
                  value={smsText}
                  onChange={(e) => setSmsText(e.target.value)}
                  placeholder="REGISTER, STOP, HELP, REPORT…"
                  className="eoc-input"
                  required
                />
                <span className="input-hint">
                  <code>REGISTER</code> | <code>STOP</code> | <code>HELP</code>
                </span>
              </div>

              <div className="form-actions full-width">
                <button type="submit" className="btn btn-secondary btn-sm" disabled={smsLoading}>
                  <Send size={13} />
                  <span>{smsLoading ? "Processing…" : "Simulate SMS"}</span>
                </button>
              </div>
            </form>

            {smsResponse ? (
              <div className="terminal-box" style={{ marginTop: "14px" }}>
                <span className="terminal-head">SMS response:</span>
                <pre>{smsResponse}</pre>
              </div>
            ) : null}
          </div>
        </div>
      </div>

      {isAdmin && token ? <DutyContactsPanel token={token} /> : null}
    </div>
  );
};
