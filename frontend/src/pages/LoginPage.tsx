import { FormEvent, useState } from "react";

import { api, SessionUser } from "../services/api";

interface LoginPageProps {
  onLogin: (session: { token: string; user: SessionUser }) => void;
}

export default function LoginPage({ onLogin }: LoginPageProps) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      onLogin(await api.login(username, password));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Login failed");
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="gate">
      <section className="gate-brand">
        <svg className="brand-water" viewBox="0 0 640 280" preserveAspectRatio="none" aria-hidden="true">
          <path
            d="M0 120c70-40 120 30 200-8s110 46 180 4 120-50 180-16 70 40 80 28v152H0Z"
            fill="#0e261f"
          />
          <path
            d="M0 176c80-28 130 24 210-4s120 36 190 2 130-40 180-10 50 28 60 18v98H0Z"
            fill="#102c24"
          />
        </svg>
        <div className="brand-copy">
          <p className="kicker">Early warning · Muzarabani</p>
          <h1>Muzaguard</h1>
          <p className="lede">
            Chadereka Ward 1. Read the gauge, hear the signs people already know, and send a warning
            only after a person says so.
          </p>
          <ol className="steps">
            <li>
              <span>01</span> Review the river
            </li>
            <li>
              <span>02</span> Record community signs
            </li>
            <li>
              <span>03</span> Approve the message
            </li>
          </ol>
        </div>
        <p className="brand-foot">Shona and English · human approval</p>
      </section>
      <section className="gate-form">
        <form className="stack" onSubmit={submit}>
          <p className="eyebrow">Field console</p>
          <h2>Sign in</h2>
          <p className="quiet">Coordinators queue and approve warnings. Viewers can read the ward.</p>
          <label>
            Username
            <input
              value={username}
              onChange={(event) => setUsername(event.target.value)}
              autoComplete="username"
              required
            />
          </label>
          <label>
            Password
            <input
              type="password"
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              autoComplete="current-password"
              required
            />
          </label>
          {error ? (
            <p className="error" role="alert">
              {error}
            </p>
          ) : null}
          <button className="btn" type="submit" disabled={busy}>
            {busy ? "Signing in…" : "Sign in"}
          </button>
        </form>
      </section>
    </main>
  );
}
