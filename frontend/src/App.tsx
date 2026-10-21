import { useCallback, useEffect, useState } from "react";
import "./App.css";

import { Sidebar } from "./components/Sidebar";
import { RiverFlowBackground } from "./components/RiverFlowBackground";
import { AlertsPage } from "./pages/AlertsPage";
import { ChannelsPage } from "./pages/ChannelsPage";
import { ForecastPage } from "./pages/ForecastPage";
import { HydrologyPage } from "./pages/HydrologyPage";
import { IksPage } from "./pages/IksPage";
import LoginPage from "./pages/LoginPage";
import { SituationDashboard } from "./pages/SituationDashboard";
import {
  AlertRecord,
  api,
  IksCorroboration,
  IksReport,
  Indicator,
  loadStoredScreen,
  loadStoredSession,
  NavScreen,
  onSessionExpired,
  onTokenUpdated,
  Reading,
  ReviewPacket,
  saveStoredScreen,
  saveStoredSession,
  SessionUser,
} from "./services/api";

export default function App() {
  const initialSession = loadStoredSession();
  const [token, setToken] = useState<string | null>(() => initialSession.token);
  const [user, setUser] = useState<SessionUser | null>(() => initialSession.user);
  const [screen, setScreen] = useState<NavScreen>(() => loadStoredScreen());
  const [deviceId, setDeviceId] = useState("ESP32-SIM-001");

  const [review, setReview] = useState<ReviewPacket | null>(null);
  const [readings, setReadings] = useState<Reading[]>([]);
  const [alerts, setAlerts] = useState<AlertRecord[]>([]);
  const [indicators, setIndicators] = useState<Indicator[]>([]);
  const [reports, setReports] = useState<IksReport[]>([]);
  const [corroboration, setCorroboration] = useState<IksCorroboration | null>(null);
  const [globalError, setGlobalError] = useState("");

  const canDecide = user?.role === "admin" || user?.role === "rescue_coordinator";

  // Persist active navigation screen across browser reloads
  useEffect(() => {
    saveStoredScreen(screen);
  }, [screen]);

  // Subscribe to background token refresh events and session expiry
  useEffect(() => {
    const unsubToken = onTokenUpdated((newToken) => {
      setToken(newToken);
    });
    const unsubExpired = onSessionExpired(() => {
      setToken(null);
      setUser(null);
    });
    return () => {
      unsubToken();
      unsubExpired();
    };
  }, []);

  // Validate or sync profile data from backend on mount when session exists
  useEffect(() => {
    if (token) {
      api.me(token)
        .then((freshUser) => {
          setUser(freshUser);
          saveStoredSession(token, loadStoredSession().refreshToken, freshUser);
        })
        .catch(() => {
          // If invalid and cannot be refreshed, onSessionExpired will trigger
        });
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const refresh = useCallback(async () => {
    if (!token) return;
    setGlobalError("");
    try {
      const [packet, latest, alertPage, register, iksReports, corrob] = await Promise.all([
        api.review(token, deviceId).catch(() => null),
        api.latestReadings(token).catch(() => []),
        api.alerts(token).catch(() => ({ results: [] })),
        api.indicators(token).catch(() => []),
        api.reports(token).catch(() => []),
        api.corroboration(token).catch(() => null),
      ]);

      if (packet) setReview(packet);
      setReadings(latest);
      setAlerts(alertPage.results || []);
      setIndicators(register);
      setReports(iksReports);
      if (corrob) setCorroboration(corrob);
    } catch (err) {
      setGlobalError(err instanceof Error ? err.message : "Failed to sync operations data.");
    }
  }, [token, deviceId]);

  useEffect(() => {
    if (token) {
      void refresh();
    }
  }, [token, refresh]);

  if (!token || !user) {
    return (
      <LoginPage
        onLogin={(session) => {
          setToken(session.token);
          setUser(session.user);
          saveStoredSession(session.token, session.refreshToken, session.user);
        }}
      />
    );
  }

  const pendingAlerts = alerts.filter((a) => a.status === "pending");

  return (
    <div className="eoc-root">
      <Sidebar
        currentScreen={screen}
        onNavigate={setScreen}
        user={user}
        pendingAlertsCount={pendingAlerts.length}
        iksReportsCount={reports.length}
        onLogout={async () => {
          await api.logout();
          setToken(null);
          setUser(null);
        }}
      />

      <div className="eoc-stage">
        <RiverFlowBackground />
        {globalError ? (
          <div className="eoc-global-alert" role="alert">
            <span>{globalError}</span>
          </div>
        ) : null}

        <main className="eoc-main-stage">
          {screen === "situation" ? (
            <SituationDashboard
              deviceId={deviceId}
              onDeviceChange={setDeviceId}
              review={review}
              readings={readings}
              alerts={alerts}
              canDecide={canDecide}
              onRefresh={refresh}
              onQueueAlert={async () => {
                const body = await api.queueAlert(token, deviceId);
                await refresh();
                if (Array.isArray(body)) {
                  return body.length
                    ? `Queued ${body.length} warning SMS for coordinator authorization.`
                    : "No high-risk condition detected; alert not needed.";
                }
                return body.detail || "Warning queued.";
              }}
              onNavigateToHydrology={() => setScreen("hydrology")}
              onNavigateToForecast={() => setScreen("forecast")}
              onNavigateToIks={() => setScreen("iks")}
              onNavigateToAlerts={() => setScreen("alerts")}
            />
          ) : null}

          {screen === "hydrology" ? (
            <HydrologyPage
              token={token}
              deviceId={deviceId}
              onDeviceChange={setDeviceId}
            />
          ) : null}

          {screen === "forecast" ? (
            <ForecastPage
              deviceId={deviceId}
              onDeviceChange={setDeviceId}
              review={review}
              canDecide={canDecide}
              onRefresh={refresh}
              onQueueAlert={async () => {
                const body = await api.queueAlert(token, deviceId);
                await refresh();
                if (Array.isArray(body)) {
                  return body.length
                    ? `Queued ${body.length} warning SMS for coordinator authorization.`
                    : "No high-risk condition detected; alert not needed.";
                }
                return body.detail || "Warning queued.";
              }}
              onNavigateToAlerts={() => setScreen("alerts")}
            />
          ) : null}

          {screen === "iks" ? (
            <IksPage
              token={token}
              reports={reports}
              indicators={indicators}
              corroboration={corroboration || review?.iks_corroboration || null}
              canReport={canDecide}
              onRefresh={refresh}
            />
          ) : null}

          {screen === "alerts" ? (
            <AlertsPage
              alerts={alerts}
              canDecide={canDecide}
              onDecide={async (alertId, action, reason) => {
                await api.decide(token, alertId, action, reason);
                await refresh();
              }}
              onRefresh={refresh}
            />
          ) : null}

          {screen === "channels" ? (
            <ChannelsPage onRefreshAll={refresh} />
          ) : null}
        </main>
      </div>
    </div>
  );
}
