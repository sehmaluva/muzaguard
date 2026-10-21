import { FormEvent, useState } from "react";
import { Send } from "lucide-react";
import { api } from "../services/api";

interface ChannelsPageProps {
  onRefreshAll: () => Promise<void>;
}

export const ChannelsPage: React.FC<ChannelsPageProps> = ({ onRefreshAll }) => {
  // WhatsApp Tester State
  const [waPhone, setWaPhone] = useState("+263771234567");
  const [waText, setWaText] = useState("river_muddy 5 -16.400 31.050");
  const [waMediaUrl, setWaMediaUrl] = useState("");
  const [waMediaType, setWaMediaType] = useState<"image" | "audio" | "none">("none");
  const [waLoading, setWaLoading] = useState(false);
  const [waResponse, setWaResponse] = useState<string | null>(null);

  // USSD Tester State
  const [ussdPhone, setUssdPhone] = useState("+263772000000");
  const [ussdInput, setUssdInput] = useState("");
  const [ussdLoading, setUssdLoading] = useState(false);
  const [ussdResponse, setUssdResponse] = useState<string | null>(null);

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
    } catch (err) {
      setUssdResponse(err instanceof Error ? `Error: ${err.message}` : "Failed to execute USSD step");
    } finally {
      setUssdLoading(false);
    }
  };

  return (
    <div className="eoc-page">
      <header className="eoc-page-header">
        <div>
          <span className="eoc-eyebrow">TELECOMMUNICATIONS & GATEWAY MANAGEMENT</span>
          <h1 className="eoc-page-title">Channel Gateways & Backend Services</h1>
        </div>
      </header>

      {/* Gateway Architecture Summary Table */}
      <div className="eoc-panel" style={{ marginBottom: "22px" }}>
        <div className="eoc-panel-header">
          <div>
            <span className="panel-kicker">INFRASTRUCTURE STATUS</span>
            <h3>Configured Ingestion & Dissemination Gateways</h3>
          </div>
        </div>

        <div className="table-responsive">
          <table className="eoc-table">
            <thead>
              <tr>
                <th>Service Name</th>
                <th>Provider / Technology</th>
                <th>Endpoint / Route</th>
                <th>Modalities Supported</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              <tr>
                <td>
                  <strong>WhatsApp Ingestion</strong>
                </td>
                <td>Meta Developer Platform (Cloud API)</td>
                <td>
                  <code>POST /api/iks/whatsapp/</code>
                </td>
                <td>Text, Field Photos, Audio Voice Notes, Location Pins</td>
                <td>
                  <span className="badge badge-risk-low">Active</span>
                </td>
              </tr>
              <tr>
                <td>
                  <strong>Outbound Emergency Alerts</strong>
                </td>
                <td>Twilio SMS Gateway (REST API)</td>
                <td>
                  <code>Twilio Client / Outbound Route</code>
                </td>
                <td>Bilingual SMS (Shona & English) to registered coordinators</td>
                <td>
                  <span className="badge badge-risk-low">Active</span>
                </td>
              </tr>
              <tr>
                <td>
                  <strong>USSD Feature Phone Gateway</strong>
                </td>
                <td>Africa's Talking Callback Service</td>
                <td>
                  <code>POST /api/iks/ussd/</code>
                </td>
                <td>Multi-level interactive dial menu (*384#) in Shona & English</td>
                <td>
                  <span className="badge badge-risk-low">Active</span>
                </td>
              </tr>
              <tr>
                <td>
                  <strong>IoT River Sensors</strong>
                </td>
                <td>ESP32 Microcontroller Telemetry</td>
                <td>
                  <code>POST /api/sensors/readings/</code>
                </td>
                <td>Ultrasonic water level (cm), tipping rain gauge, soil moisture</td>
                <td>
                  <span className="badge badge-risk-low">Streaming</span>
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
              <span className="panel-kicker">INGESTION DIAGNOSTICS</span>
              <h3>Meta WhatsApp Cloud Webhook Tester</h3>
              <p className="text-muted">
                Simulate incoming Meta Cloud API webhook events with text, photo URLs, or audio voice note URLs.
              </p>
            </div>
          </div>

          <div className="eoc-panel-body">
            <form onSubmit={handleTestWhatsApp} className="eoc-form-grid">
              <div className="form-group full-width">
                <label htmlFor="wa-phone">Sender Phone Number:</label>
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
                <label htmlFor="wa-text">Message Body (Indicator Confidence Lat Lng):</label>
                <input
                  id="wa-text"
                  type="text"
                  value={waText}
                  onChange={(e) => setWaText(e.target.value)}
                  className="eoc-input"
                  required
                />
                <span className="input-hint">Example: river_muddy 5 -16.400 31.050</span>
              </div>

              <div className="form-group">
                <label htmlFor="wa-media-type">Optional Attached Media:</label>
                <select
                  id="wa-media-type"
                  value={waMediaType}
                  onChange={(e) => setWaMediaType(e.target.value as "image" | "audio" | "none")}
                  className="eoc-select"
                >
                  <option value="none">None (Text Only)</option>
                  <option value="image">Photo / Picture</option>
                  <option value="audio">Audio Voice Note</option>
                </select>
              </div>

              {waMediaType !== "none" ? (
                <div className="form-group full-width">
                  <label htmlFor="wa-media-url">Media Direct URL:</label>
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
                  <span>{waLoading ? "Submitting…" : "Post to WhatsApp Webhook"}</span>
                </button>
              </div>
            </form>

            {waResponse ? (
              <div className="terminal-box" style={{ marginTop: "14px" }}>
                <span className="terminal-head">Webhook Response (JSON):</span>
                <pre>{waResponse}</pre>
              </div>
            ) : null}
          </div>
        </div>

        {/* USSD Callback Tester */}
        <div className="eoc-panel">
          <div className="eoc-panel-header">
            <div>
              <span className="panel-kicker">SESSION DIAGNOSTICS</span>
              <h3>USSD Callback Menu Tester (*384#)</h3>
              <p className="text-muted">
                Test sequential USSD session strings handled by the Africa's Talking callback handler.
              </p>
            </div>
          </div>

          <div className="eoc-panel-body">
            <form onSubmit={handleTestUssd} className="eoc-form-grid">
              <div className="form-group full-width">
                <label htmlFor="ussd-phone">Subscriber Phone:</label>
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
                <label htmlFor="ussd-string">USSD Session String:</label>
                <input
                  id="ussd-string"
                  type="text"
                  value={ussdInput}
                  onChange={(e) => setUssdInput(e.target.value)}
                  placeholder="Leave empty for root menu, or 1, 1*4, 1*4*1"
                  className="eoc-input"
                />
                <span className="input-hint">
                  Empty = Start screen | <code>1</code> = Select Indicator | <code>1*5</code> = Set Confidence | <code>1*5*1</code> = Confirm
                </span>
              </div>

              <div className="form-actions full-width">
                <button type="submit" className="btn btn-secondary btn-sm" disabled={ussdLoading}>
                  <Send size={13} />
                  <span>{ussdLoading ? "Executing…" : "Send USSD Request"}</span>
                </button>
              </div>
            </form>

            {ussdResponse ? (
              <div className="terminal-box" style={{ marginTop: "14px" }}>
                <span className="terminal-head">USSD Session Output (Text):</span>
                <pre>{ussdResponse}</pre>
              </div>
            ) : null}
          </div>
        </div>
      </div>
    </div>
  );
};
