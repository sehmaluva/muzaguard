import { FormEvent, useState } from "react";

import { api, Indicator } from "../services/api";

interface ReportPageProps {
  token: string;
  canReport: boolean;
  indicators: Indicator[];
  onSaved: () => void;
}

export default function ReportPage({ token, canReport, indicators, onSaved }: ReportPageProps) {
  const [code, setCode] = useState(indicators[0]?.code ?? "");
  const [confidence, setConfidence] = useState(3);
  const [lat, setLat] = useState("-16.40");
  const [lng, setLng] = useState("31.05");
  const [notes, setNotes] = useState("");
  const [message, setMessage] = useState("");
  const [reply, setReply] = useState("");
  const [ussdText, setUssdText] = useState("");
  const [ussdScreen, setUssdScreen] = useState("Press Start to open the USSD menu.");
  const [ussdChoice, setUssdChoice] = useState("");
  const [phone, setPhone] = useState("263771110000");
  const [whatsappText, setWhatsappText] = useState("river_muddy 4 -16.40 31.05");

  async function saveFocal(event: FormEvent) {
    event.preventDefault();
    setMessage("");
    try {
      await api.createReport(token, {
        indicator_code: code,
        confidence,
        location: { lat: Number(lat), lng: Number(lng) },
        notes,
      });
      setNotes("");
      setMessage("Report saved for the reviewer.");
      onSaved();
    } catch (err) {
      setMessage(err instanceof Error ? err.message : "Could not save the report");
    }
  }

  async function startUssd() {
    setUssdText("");
    setUssdScreen(await api.ussd("", phone));
  }

  async function answerUssd(event: FormEvent) {
    event.preventDefault();
    const next = ussdText ? `${ussdText}*${ussdChoice}` : ussdChoice;
    setUssdText(next);
    setUssdChoice("");
    const screen = await api.ussd(next, phone);
    setUssdScreen(screen);
    if (screen.startsWith("END")) onSaved();
  }

  async function sendWhatsapp(event: FormEvent) {
    event.preventDefault();
    setMessage("");
    setReply("");
    try {
      const result = await api.whatsapp(phone, whatsappText);
      setReply(result.replies.map((item) => item.reply).join(" "));
      if (result.replies.some((item) => item.saved)) onSaved();
    } catch (err) {
      setMessage(err instanceof Error ? err.message : "WhatsApp report was not saved");
    }
  }

  return (
    <div className="report">
      {message ? (
        <p className="notice" role="status">
          {message}
        </p>
      ) : null}
      <div className="channels">
        <section className="panel focal">
          <header className="panel-head">
            <div>
              <p className="eyebrow">In person</p>
              <h2>Focal person</h2>
            </div>
          </header>
          {canReport ? (
            <form className="field-grid" onSubmit={saveFocal}>
              <label className="wide">
                Indicator
                <select value={code} onChange={(event) => setCode(event.target.value)}>
                  {indicators.map((indicator) => (
                    <option key={indicator.code} value={indicator.code}>
                      {indicator.name_en} / {indicator.name_sn}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                Confidence (1–5)
                <input
                  type="number"
                  min={1}
                  max={5}
                  value={confidence}
                  onChange={(event) => setConfidence(Number(event.target.value))}
                />
              </label>
              <label>
                Latitude
                <input value={lat} onChange={(event) => setLat(event.target.value)} required />
              </label>
              <label>
                Longitude
                <input value={lng} onChange={(event) => setLng(event.target.value)} required />
              </label>
              <label className="wide">
                Notes
                <textarea value={notes} onChange={(event) => setNotes(event.target.value)} />
              </label>
              <div className="wide">
                <button className="btn" type="submit">
                  Save report
                </button>
              </div>
            </form>
          ) : (
            <p className="quiet">A rescue coordinator records focal-person reports.</p>
          )}
        </section>

        <section className="panel handset-panel">
          <header className="panel-head">
            <div>
              <p className="eyebrow">Feature phone</p>
              <h2>USSD</h2>
            </div>
          </header>
          <p className="quiet">Sandbox session for the Africa&apos;s Talking callback.</p>
          <div className="handset">
            <div className="earpiece" />
            <pre>{ussdScreen}</pre>
          </div>
          <form className="ussd-actions" onSubmit={answerUssd}>
            <input
              value={ussdChoice}
              onChange={(event) => setUssdChoice(event.target.value)}
              placeholder="Menu choice"
              aria-label="USSD choice"
            />
            <button className="btn ghost" type="button" onClick={startUssd}>
              Start
            </button>
            <button className="btn" type="submit">
              Send
            </button>
          </form>
        </section>

        <section className="panel chat-panel">
          <header className="panel-head">
            <div>
              <p className="eyebrow">Phone message</p>
              <h2>WhatsApp</h2>
            </div>
          </header>
          <p className="quiet">
            Write <span className="mono">indicator confidence latitude longitude</span>. A gateway
            posts the same body.
          </p>
          <form className="chat" onSubmit={sendWhatsapp}>
            <div className="chat-bar">MuzaGuard</div>
            <label>
              Sender number
              <input value={phone} onChange={(event) => setPhone(event.target.value)} required />
            </label>
            <label>
              Message
              <textarea
                value={whatsappText}
                onChange={(event) => setWhatsappText(event.target.value)}
                required
              />
            </label>
            {reply ? <p className="bubble">{reply}</p> : null}
            <button className="btn" type="submit">
              Send WhatsApp report
            </button>
          </form>
        </section>
      </div>
    </div>
  );
}
