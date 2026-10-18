import { useCallback, useEffect, useState } from "react";

import "./App.css";
import LoginPage from "./pages/LoginPage";
import RegisterPage from "./pages/RegisterPage";
import ReportPage from "./pages/ReportPage";
import ReviewPage from "./pages/ReviewPage";
import { AlertRecord, api, Indicator, Reading, ReviewPacket, SessionUser } from "./services/api";

type Screen = "review" | "report" | "register";

function App() {
  const [token, setToken] = useState<string | null>(null);
  const [user, setUser] = useState<SessionUser | null>(null);
  const [screen, setScreen] = useState<Screen>("review");
  const [deviceId, setDeviceId] = useState("ESP32-SIM-001");
  const [review, setReview] = useState<ReviewPacket | null>(null);
  const [readings, setReadings] = useState<Reading[]>([]);
  const [alerts, setAlerts] = useState<AlertRecord[]>([]);
  const [indicators, setIndicators] = useState<Indicator[]>([]);
  const [error, setError] = useState("");

  const canDecide = user?.role === "admin" || user?.role === "rescue_coordinator";

  const refresh = useCallback(async () => {
    if (!token) return;
    setError("");
    try {
      const [packet, latest, alertPage, register] = await Promise.all([
        api.review(token, deviceId),
        api.latestReadings(token),
        api.alerts(token, deviceId),
        api.indicators(token),
      ]);
      setReview(packet);
      setReadings(latest);
      setAlerts(alertPage.results);
      setIndicators(register);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load the dashboard");
    }
  }, [token, deviceId]);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  if (!token || !user) {
    return (
      <LoginPage
        onLogin={(session) => {
          setToken(session.token);
          setUser(session.user);
        }}
      />
    );
  }

  return (
    <div className="shell">
      <header className="topbar">
        <div>
          <p className="eyebrow">Muzaguard · Chadereka Ward 1</p>
          <strong>
            {user.username} · {user.role.replace("_", " ")}
          </strong>
        </div>
        <nav>
          <button type="button" className={screen === "review" ? "active" : ""} onClick={() => setScreen("review")}>
            Review
          </button>
          <button type="button" className={screen === "report" ? "active" : ""} onClick={() => setScreen("report")}>
            Report IKS
          </button>
          <button type="button" className={screen === "register" ? "active" : ""} onClick={() => setScreen("register")}>
            Register
          </button>
          <button
            type="button"
            onClick={() => {
              setToken(null);
              setUser(null);
            }}
          >
            Sign out
          </button>
        </nav>
      </header>
      <div className="device-row">
        <label>
          Device
          <input value={deviceId} onChange={(event) => setDeviceId(event.target.value)} />
        </label>
        <button type="button" onClick={() => void refresh()}>
          Refresh
        </button>
      </div>
      {error ? <p className="error">{error}</p> : null}
      <main>
        {screen === "review" ? (
          <ReviewPage
            deviceId={deviceId}
            review={review}
            readings={readings}
            alerts={alerts}
            canDecide={canDecide}
            onQueue={async () => {
              const body = await api.queueAlert(token, deviceId);
              await refresh();
              if (Array.isArray(body)) {
                return body.length
                  ? `Queued ${body.length} warning${body.length === 1 ? "" : "s"} for approval.`
                  : "No warning was queued.";
              }
              return body.detail;
            }}
            onDecide={async (alertId, action, reason) => {
              await api.decide(token, alertId, action, reason);
              await refresh();
            }}
          />
        ) : null}
        {screen === "report" ? (
          <ReportPage
            token={token}
            canReport={canDecide}
            indicators={indicators}
            onSaved={() => void refresh()}
          />
        ) : null}
        {screen === "register" ? <RegisterPage indicators={indicators} /> : null}
      </main>
    </div>
  );
}

export default App;
