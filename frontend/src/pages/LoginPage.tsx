import { FormEvent, useState } from "react";
import { Lock, User } from "lucide-react";
import { api, SessionUser } from "../services/api";
import { OrbitingEarthBackground } from "../components/OrbitingEarthBackground";

interface LoginPageProps {
  onLogin: (session: {
    token: string;
    refreshToken?: string;
    user: SessionUser;
  }) => void;
}

export default function LoginPage({ onLogin }: LoginPageProps) {
  const [username, setUsername] = useState("rescue");
  const [password, setPassword] = useState("rescue123");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      onLogin(await api.login(username, password));
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Authentication failed. Check credentials.",
      );
    } finally {
      setBusy(false);
    }
  }

  const fillAccount = (user: "admin" | "rescue" | "viewer") => {
    setUsername(user);
    setPassword({ admin: "admin123", rescue: "rescue123", viewer: "viewer123" }[user]);
    setError("");
  };

  return (
    <main className="eoc-gate-container">
      <OrbitingEarthBackground />
      <div className="eoc-gate-card">
        <div className="gate-header">
          <img src="/favicon.svg" alt="" width={56} height={56} className="brand-mark brand-mark-lg" />
          <h2>MuzaGuard</h2>
          <p className="gate-subtitle">
            Muzarabani District Flood Early Warning System
          </p>
        </div>

        <form onSubmit={submit} className="gate-form-stack">
          {error ? (
            <div className="eoc-banner banner-danger" role="alert">
              <span>{error}</span>
            </div>
          ) : null}

          <div className="form-group full-width">
            <label htmlFor="login-username">Operator Username:</label>
            <div className="input-with-icon">
              <User size={16} className="input-icon" />
              <input
                id="login-username"
                type="text"
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                autoComplete="username"
                required
                className="eoc-input"
              />
            </div>
          </div>

          <div className="form-group full-width">
            <label htmlFor="login-password">Operator Password:</label>
            <div className="input-with-icon">
              <Lock size={16} className="input-icon" />
              <input
                id="login-password"
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                autoComplete="current-password"
                required
                className="eoc-input"
              />
            </div>
          </div>

          <button
            type="submit"
            className="btn btn-primary btn-block"
            disabled={busy}
          >
            {busy ? "Authenticating Operator…" : "Access Operations Center"}
          </button>

          <div className="demo-accounts-row">
            <span className="demo-label">Quick Sign-in:</span>
            <button
              type="button"
              className="btn-link"
              onClick={() => fillAccount("rescue")}
            >
              Coordinator
            </button>
            <span className="dot-sep">·</span>
            <button
              type="button"
              className="btn-link"
              onClick={() => fillAccount("admin")}
            >
              Admin
            </button>
            <span className="dot-sep">·</span>
            <button
              type="button"
              className="btn-link"
              onClick={() => fillAccount("viewer")}
            >
              Viewer
            </button>
          </div>
        </form>
      </div>
    </main>
  );
}
