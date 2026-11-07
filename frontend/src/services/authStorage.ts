import { NavScreen, SessionUser } from "../types";

const TOKEN_KEY = "muzaguard_access_token";
const REFRESH_TOKEN_KEY = "muzaguard_refresh_token";
const USER_KEY = "muzaguard_session_user";
const SCREEN_KEY = "muzaguard_active_screen";

export interface StoredSession {
  token: string | null;
  refreshToken: string | null;
  user: SessionUser | null;
}

type TokenListener = (token: string) => void;
type ExpiredListener = () => void;

const tokenListeners = new Set<TokenListener>();
const expiredListeners = new Set<ExpiredListener>();

export function onTokenUpdated(listener: TokenListener): () => void {
  tokenListeners.add(listener);
  return () => {
    tokenListeners.delete(listener);
  };
}

export function onSessionExpired(listener: ExpiredListener): () => void {
  expiredListeners.add(listener);
  return () => {
    expiredListeners.delete(listener);
  };
}

export function notifySessionExpired(): void {
  clearStoredSession();
  expiredListeners.forEach((fn) => fn());
}

export function loadStoredSession(): StoredSession {
  try {
    const token = localStorage.getItem(TOKEN_KEY);
    const refreshToken = localStorage.getItem(REFRESH_TOKEN_KEY);
    const rawUser = localStorage.getItem(USER_KEY);
    let user: SessionUser | null = null;
    if (rawUser) {
      try {
        const parsed = JSON.parse(rawUser);
        if (parsed && typeof parsed === "object" && typeof parsed.username === "string" && parsed.username.length > 0) {
          user = parsed as SessionUser;
        } else {
          // Corrupted or invalid user JSON stored, purge it
          localStorage.removeItem(USER_KEY);
          user = null;
        }
      } catch {
        localStorage.removeItem(USER_KEY);
        user = null;
      }
    }
    return { token, refreshToken, user };
  } catch {
    return { token: null, refreshToken: null, user: null };
  }
}

export function saveStoredSession(
  token: string,
  refreshToken: string | null | undefined,
  user: SessionUser
): void {
  try {
    if (!user || typeof user !== "object" || typeof user.username !== "string") {
      return;
    }
    localStorage.setItem(TOKEN_KEY, token);
    if (refreshToken) {
      localStorage.setItem(REFRESH_TOKEN_KEY, refreshToken);
    }
    localStorage.setItem(USER_KEY, JSON.stringify(user));
  } catch (err) {
    console.error("Failed to save auth session to localStorage", err);
  }
}

export function updateStoredToken(token: string): void {
  try {
    localStorage.setItem(TOKEN_KEY, token);
    tokenListeners.forEach((fn) => fn(token));
  } catch (err) {
    console.error("Failed to update token in localStorage", err);
  }
}

export function clearStoredSession(): void {
  try {
    localStorage.removeItem(TOKEN_KEY);
    localStorage.removeItem(REFRESH_TOKEN_KEY);
    localStorage.removeItem(USER_KEY);
  } catch (err) {
    console.error("Failed to clear auth session from localStorage", err);
  }
}

const VALID_SCREENS: readonly NavScreen[] = [
  "situation",
  "hydrology",
  "nodes",
  "forecast",
  "iks",
  "alerts",
  "channels",
];

export function loadStoredScreen(): NavScreen {
  try {
    const screen = localStorage.getItem(SCREEN_KEY);
    if (screen && (VALID_SCREENS as readonly string[]).includes(screen)) {
      return screen as NavScreen;
    }
  } catch {
    // ignore storage access errors
  }
  return "situation";
}

export function saveStoredScreen(screen: NavScreen): void {
  try {
    localStorage.setItem(SCREEN_KEY, screen);
  } catch {
    // ignore storage access errors
  }
}
