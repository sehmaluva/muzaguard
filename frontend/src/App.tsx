import { useCallback, useEffect, useRef, useState } from "react";
import {
  Activity,
  AlertTriangle,
  BookOpen,
  Cpu,
  MapPin,
  Menu,
  Waves,
} from "lucide-react";
import "./App.css";

import { POLL_INTERVAL_MS, usePolling } from "./hooks/usePolling";
import { HarareClock } from "./components/HarareClock";
import { Sidebar } from "./components/Sidebar";
import { RiverFlowBackground } from "./components/RiverFlowBackground";
import { AlertsPage } from "./pages/AlertsPage";
import { ChannelsPage } from "./pages/ChannelsPage";
import { CommunityPage } from "./pages/CommunityPage";
import { ForecastPage } from "./pages/ForecastPage";
import { HydrologyPage } from "./pages/HydrologyPage";
import { NodesPage } from "./pages/NodesPage";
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
  const [deviceId, setDeviceId] = useState("ESP32-STATION-01");

  const [review, setReview] = useState<ReviewPacket | null>(null);
  const [readings, setReadings] = useState<Reading[]>([]);
  const [alerts, setAlerts] = useState<AlertRecord[]>([]);
  const [indicators, setIndicators] = useState<Indicator[]>([]);
  const [reports, setReports] = useState<IksReport[]>([]);
  const [corroboration, setCorroboration] = useState<IksCorroboration | null>(null);
  const [globalError, setGlobalError] = useState("");
  const [menuOpen, setMenuOpen] = useState(false);
  const [navCollapsed, setNavCollapsed] = useState(false);
  const [isDesktopNav, setIsDesktopNav] = useState(() =>
    typeof window !== "undefined" ? window.matchMedia("(min-width: 961px)").matches : true
  );
  const [unreadIks, setUnreadIks] = useState(0);
  const [updatedAt, setUpdatedAt] = useState<Date | null>(null);
  const [alertToast, setAlertToast] = useState("");
  const seenAlertIds = useRef<Set<number> | null>(null);
  const refreshInFlight = useRef(false);

  const canDecide = user?.role === "admin" || user?.role === "rescue_coordinator";
  const isAdmin = user?.role === "admin" || Boolean(user?.is_superuser);

  // Persist active navigation screen across browser reloads
  useEffect(() => {
    saveStoredScreen(screen);
  }, [screen]);

  useEffect(() => {
    if (screen === "community" && user && !isAdmin) {
      setScreen("situation");
    }
  }, [screen, user, isAdmin]);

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
    if (!token || refreshInFlight.current) return;
    refreshInFlight.current = true;
    try {
      const [packet, latest, alertPage, register, iksReports, corrob, unread] = await Promise.all([
        api.review(token, deviceId).catch(() => null),
        api.latestReadings(token).catch(() => null),
        api.alerts(token).catch(() => null),
        api.indicators(token).catch(() => null),
        api.reports(token).catch(() => null),
        api.corroboration(token).catch(() => null),
        api.unreadIksCount(token).catch(() => null),
      ]);

      if (packet) setReview(packet);
      if (latest) setReadings(latest);
      if (alertPage) {
        const nextAlerts = alertPage.results || [];
        if (seenAlertIds.current) {
          const fresh = nextAlerts.filter((item) => !seenAlertIds.current?.has(item.id));
          if (fresh.length > 0) {
            setAlertToast(
              fresh.length === 1
                ? "New flood alert received."
                : `${fresh.length} new flood alerts received.`
            );
          }
        }
        seenAlertIds.current = new Set(nextAlerts.map((item) => item.id));
        setAlerts(nextAlerts);
      }
      if (register) setIndicators(register);
      if (iksReports) setReports(iksReports);
      if (corrob) setCorroboration(corrob);
      if (unread) setUnreadIks(unread.unread_count);
      setUpdatedAt(new Date());
      setGlobalError("");
    } catch (err) {
      setGlobalError(err instanceof Error ? err.message : "Failed to sync operations data.");
    } finally {
      refreshInFlight.current = false;
    }
  }, [token, deviceId]);

  useEffect(() => {
    seenAlertIds.current = null;
  }, [token]);

  useEffect(() => {
    if (token) {
      void refresh();
    }
  }, [token, refresh]);

  usePolling(() => {
    void refresh();
  }, POLL_INTERVAL_MS, Boolean(token));

  useEffect(() => {
    if (!alertToast) return;
    const timer = window.setTimeout(() => setAlertToast(""), 6000);
    return () => window.clearTimeout(timer);
  }, [alertToast]);

  useEffect(() => {
    const media = window.matchMedia("(min-width: 961px)");
    const apply = () => {
      setIsDesktopNav(media.matches);
      if (media.matches) setMenuOpen(false);
    };
    apply();
    media.addEventListener("change", apply);
    return () => media.removeEventListener("change", apply);
  }, []);

  useEffect(() => {
    if (!menuOpen || isDesktopNav) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setMenuOpen(false);
        document.getElementById("open-navigation")?.focus();
      }
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [menuOpen, isDesktopNav]);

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
  const navigate = (next: NavScreen) => {
    setScreen(next);
  };

  const bottomNav: Array<{ id: NavScreen; label: string; icon: typeof Activity; count?: number }> = [
    { id: "situation", label: "Overview", icon: Activity },
    { id: "hydrology", label: "River", icon: Waves },
    { id: "nodes", label: "Nodes", icon: MapPin },
    { id: "forecast", label: "Decision", icon: Cpu },
    { id: "iks", label: "IKS", icon: BookOpen, count: unreadIks },
    { id: "alerts", label: "Alerts", icon: AlertTriangle, count: pendingAlerts.length },
  ];

  return (
    <div className={`eoc-root ${navCollapsed ? "is-nav-collapsed" : ""}`}>
      {menuOpen && !isDesktopNav ? (
        <button
          type="button"
          className="eoc-nav-backdrop"
          aria-label="Close menu"
          onClick={() => setMenuOpen(false)}
        />
      ) : null}
      <Sidebar
        currentScreen={screen}
        onNavigate={navigate}
        user={user}
        pendingAlertsCount={pendingAlerts.length}
        unreadIksCount={unreadIks}
        open={menuOpen}
        collapsed={navCollapsed}
        onToggleCollapse={() => setNavCollapsed((value) => !value)}
        onClose={() => {
          setMenuOpen(false);
          document.getElementById("open-navigation")?.focus();
        }}
        showDirectory={isAdmin}
        onLogout={async () => {
          await api.logout();
          setToken(null);
          setUser(null);
        }}
      />

      <div className="eoc-stage">
        <header className="eoc-mobile-bar">
          <button
            type="button"
            className="icon-btn"
            id="open-navigation"
            aria-label={menuOpen ? "Close navigation" : "Open navigation"}
            aria-controls="app-sidebar"
            aria-expanded={menuOpen}
            onClick={() => setMenuOpen((open) => !open)}
          >
            <Menu size={20} />
          </button>
          <div className="eoc-mobile-brand">
            <strong>MuzaGuard</strong>
            <span>Chadereka Ward 1</span>
          </div>
        </header>
        <RiverFlowBackground />
        <div className="eoc-topbar">
          <p className="live-update-note" role="status">
            <span className="live-dot" aria-hidden="true" />
            {updatedAt
              ? `Data refreshed ${updatedAt.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit", second: "2-digit" })}`
              : "Waiting for the first data refresh"}
            <span className="live-update-hint">
              Refreshes every {POLL_INTERVAL_MS / 1000} seconds while in use
            </span>
          </p>
          <HarareClock />
        </div>
        {alertToast ? (
          <div className="live-toast" role="status">
            {alertToast}
          </div>
        ) : null}
        {globalError ? (
          <div className="eoc-global-alert" role="alert">
            <span>{globalError}</span>
          </div>
        ) : null}

        <main className="eoc-main-stage">
          {screen === "situation" ? (
            <SituationDashboard
              token={token}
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
                  return body.length ? `Sent ${body.length} automatic warning SMS.` : "No alert was sent.";
                }
                return body.detail || "Warning sent.";
              }}
              onAllClear={async () => {
                await api.allClear(token, deviceId);
                await refresh();
                return "All clear. Alerts stay quiet until the level returns to normal.";
              }}
              onNavigateToHydrology={() => navigate("hydrology")}
              onNavigateToForecast={() => navigate("forecast")}
              onNavigateToIks={() => navigate("iks")}
              onNavigateToAlerts={() => navigate("alerts")}
              onNavigateToCommunity={isAdmin ? () => navigate("community") : undefined}
            />
          ) : null}

          {screen === "hydrology" ? (
            <HydrologyPage
              token={token}
              deviceId={deviceId}
              onDeviceChange={setDeviceId}
            />
          ) : null}

          {screen === "nodes" ? (
            <NodesPage
              token={token}
              deviceId={deviceId}
              onDeviceChange={setDeviceId}
              refreshToken={updatedAt ? updatedAt.toISOString() : ""}
              canEdit={canDecide}
              isAdmin={isAdmin}
              onOpenOverview={(id) => {
                setDeviceId(id);
                navigate("situation");
              }}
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
                    ? `Sent ${body.length} automatic warning SMS.`
                    : "No alert was sent.";
                }
                return body.detail || "Warning queued.";
              }}
              onNavigateToAlerts={() => navigate("alerts")}
            />
          ) : null}

          {screen === "iks" ? (
            <IksPage
              token={token}
              reports={reports}
              indicators={indicators}
              corroboration={corroboration || review?.iks_corroboration || null}
              canReport={canDecide}
              unreadCount={unreadIks}
              onRefresh={refresh}
            />
          ) : null}

          {screen === "alerts" ? (
            <AlertsPage
              alerts={alerts}
              canDecide={canDecide}
              canViewPhones={isAdmin}
              token={token}
              onDecide={async (alertId, action, reason, messages) => {
                await api.decide(token, alertId, action, reason, messages);
                await refresh();
              }}
              onRefresh={refresh}
            />
          ) : null}

          {screen === "community" && isAdmin ? (
            <CommunityPage
              token={token}
              currentUser={user}
              canManage={canDecide}
              onRefreshAll={refresh}
            />
          ) : null}

          {screen === "channels" ? (
            <ChannelsPage token={token} onRefreshAll={refresh} />
          ) : null}
        </main>
        <nav className="eoc-bottom-nav" aria-label="Primary">
          {bottomNav.map((item) => {
            const Icon = item.icon;
            return (
              <button
                key={item.id}
                type="button"
                className={`bottom-nav-item ${screen === item.id ? "active" : ""}`}
                onClick={() => navigate(item.id)}
                aria-current={screen === item.id ? "page" : undefined}
              >
                <Icon size={18} />
                <span>{item.label}</span>
                {item.count ? <em className="bottom-nav-count">{item.count}</em> : null}
              </button>
            );
          })}
        </nav>
      </div>
    </div>
  );
}
