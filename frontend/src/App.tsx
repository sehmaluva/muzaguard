import { useCallback, useEffect, useState } from "react";

import "./App.css";
import LoginPage from "./pages/LoginPage";
import RegisterPage from "./pages/RegisterPage";
import ReportPage from "./pages/ReportPage";
import ReviewPage from "./pages/ReviewPage";
import { AlertRecord, api, Indicator, Reading, ReviewPacket, SessionUser } from "./services/api";

type Screen = "review" | "report" | "register";

const PAGE: Record<Screen, { kicker: string; title: string }> = {
  review: { kicker: "Operations", title: "Situation" },
  report: { kicker: "Indigenous knowledge", title: "Report a sign" },
  register: { kicker: "Ward register", title: "Flood signs" },
};

function WavesIcon() {
  return (
    <svg viewBox="0 0 24 24" aria-hidden="true">
      <path d="M3 9c2-2 3.2-2 5.2 0s3.2 2 5.2 0 3.2-2 5.2 0" />
      <path d="M3 15c2-2 3.2-2 5.2 0s3.2 2 5.2 0 3.2-2 5.2 0" />
    </svg>
  );
}

function SignIcon() {
  return (
    <svg viewBox="0 0 24 24" aria-hidden="true">
      <path d="M6 18V6h8l2 2h2v10H6z" />
      <path d="M9 11h6M9 14h4" />
    </svg>
  );
}

function BookIcon() {
  return (
    <svg viewBox="0 0 24 24" aria-hidden="true">
      <path d="M5 5.5A2.5 2.5 0 0 1 7.5 3H19v16H7.5A2.5 2.5 0 0 0 5 21.5z" />
      <path d="M5 5.5V21" />
    </svg>
  );
}

function roleLabel(role: string) {
  return role.replace(/_/g, " ");
}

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

  const page = PAGE[screen];

  return (
    <div className="app">
      <aside className="rail">
        <div className="brand">
          <span className="mark">Mz</span>
          <div>
            <strong>Muzaguard</strong>
            <span>Chadereka Ward 1</span>
          </div>
        </div>
        <nav>
          <button
            type="button"
            className={screen === "review" ? "nav-item active" : "nav-item"}
            aria-current={screen === "review" ? "page" : undefined}
            onClick={() => setScreen("review")}
          >
            <WavesIcon />
            Situation
          </button>
          <button
            type="button"
            className={screen === "report" ? "nav-item active" : "nav-item"}
            aria-current={screen === "report" ? "page" : undefined}
            onClick={() => setScreen("report")}
          >
            <SignIcon />
            Report IKS
          </button>
          <button
            type="button"
            className={screen === "register" ? "nav-item active" : "nav-item"}
            aria-current={screen === "register" ? "page" : undefined}
            onClick={() => setScreen("register")}
          >
            <BookIcon />
            Register
          </button>
        </nav>
        <div className="rail-foot">
          <div className="who">
            <span className="avatar">{user.username.slice(0, 1).toUpperCase()}</span>
            <div>
              <strong>{user.username}</strong>
              <span>{roleLabel(user.role)}</span>
            </div>
          </div>
          <button
            type="button"
            className="rail-out"
            onClick={() => {
              setToken(null);
              setUser(null);
            }}
          >
            Sign out
          </button>
        </div>
      </aside>
      <div className="stage">
        <header className="stage-bar">
          <div>
            <p className="eyebrow">{page.kicker}</p>
            <h1>{page.title}</h1>
          </div>
          <div className="stage-tools">
            <label>
              Device
              <input value={deviceId} onChange={(event) => setDeviceId(event.target.value)} />
            </label>
            <button className="btn ghost" type="button" onClick={() => void refresh()}>
              Refresh
            </button>
          </div>
        </header>
        {error ? (
          <p className="error" role="alert">
            {error}
          </p>
        ) : null}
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
    </div>
  );
}

export default App;
