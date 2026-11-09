import { FormEvent, useEffect, useMemo, useState } from "react";
import { MapPin, Radio, Search, TriangleAlert } from "lucide-react";
import { NodeMap } from "../components/NodeMap";
import { HydroChart } from "../components/charts/HydroChart";
import { chartScaleFor } from "../components/charts/chartData";
import { LiveReadingsStatus } from "../components/LiveReadingsStatus";
import { DEMO_LIVE_POLL_MS, LIVE_READING_POLL_MS, useLiveDeviceReadings } from "../hooks/useLiveReadings";
import { DEMO_CHART_MINUTES, recentChartReadings } from "../components/charts/chartData";
import { api } from "../services/api";
import { MonitoringNodeSummary, MonitoringOverview } from "../types";

interface NodesPageProps {
  token: string;
  deviceId: string;
  onDeviceChange: (id: string) => void;
  refreshToken: string;
  canEdit: boolean;
  isAdmin?: boolean;
  onOpenOverview?: (deviceId: string) => void;
}

function formatWhen(iso: string | null | undefined) {
  if (!iso) return "No timestamp";
  return new Date(iso).toLocaleString("en-GB", {
    day: "2-digit",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function levelLabel(level: MonitoringNodeSummary["alert_level"]) {
  if (level === "high") return "High";
  if (level === "moderate") return "Moderate";
  if (level === "normal") return "Normal";
  return "Unknown";
}

function contactLabel(contact: string) {
  if (contact === "reporting") return "Reporting";
  if (contact === "stale") return "Stale";
  if (contact === "silent") return "No contact";
  return contact;
}

export function NodesPage({ token, deviceId, onDeviceChange, refreshToken, canEdit, isAdmin = false, onOpenOverview }: NodesPageProps) {
  const [overview, setOverview] = useState<MonitoringOverview | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [offline, setOffline] = useState(() => (typeof navigator !== "undefined" ? !navigator.onLine : false));
  const [tilesFailed, setTilesFailed] = useState(false);
  const [query, setQuery] = useState("");
  const [selectedId, setSelectedId] = useState(deviceId);
  const demoStation = (overview?.nodes ?? []).find((node) => node.device_id === selectedId);
  const liveHistory = useLiveDeviceReadings(
    token,
    selectedId,
    demoStation?.indoor_demo ? 600 : 240,
    demoStation?.indoor_demo ? DEMO_LIVE_POLL_MS : LIVE_READING_POLL_MS,
  );
  const history = liveHistory.readings;
  const historyError = liveHistory.error;
  const historyLoading = Boolean(selectedId) && !liveHistory.updatedAt && !historyError;
  const [ward, setWard] = useState("");
  const [village, setVillage] = useState("");
  const [name, setName] = useState("");
  const [saveError, setSaveError] = useState("");
  const [saving, setSaving] = useState(false);
  const [setupOpen, setSetupOpen] = useState(false);
  const [setupId, setSetupId] = useState("");
  const [setupName, setSetupName] = useState("");
  const [setupVillage, setSetupVillage] = useState("");
  const [setupSimulated, setSetupSimulated] = useState(false);
  const [setupOutside, setSetupOutside] = useState(false);
  const [setupKey, setSetupKey] = useState(false);
  const [setupDemo, setSetupDemo] = useState(false);
  const [demoOn, setDemoOn] = useState(false);
  const [demoHeight, setDemoHeight] = useState("30");
  const [demoWatch, setDemoWatch] = useState("10");
  const [demoDanger, setDemoDanger] = useState("5");
  const [demoWindow, setDemoWindow] = useState("2");
  const [setupError, setSetupError] = useState("");
  const [setupSaving, setSetupSaving] = useState(false);
  const [issuedKey, setIssuedKey] = useState("");
  const [dutyName, setDutyName] = useState("");
  const [dutyPhone, setDutyPhone] = useState("");
  const [backupName, setBackupName] = useState("");
  const [backupPhone, setBackupPhone] = useState("");
  const [dutySaved, setDutySaved] = useState("");
  const [backupSaved, setBackupSaved] = useState("");
  const [dutyError, setDutyError] = useState("");

  useEffect(() => {
    const on = () => setOffline(false);
    const off = () => setOffline(true);
    window.addEventListener("online", on);
    window.addEventListener("offline", off);
    return () => {
      window.removeEventListener("online", on);
      window.removeEventListener("offline", off);
    };
  }, []);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    api
      .monitoringNodes(token)
      .then((body) => {
        if (cancelled) return;
        setOverview(body);
        setError("");
      })
      .catch((err: unknown) => {
        if (cancelled) return;
        setError(err instanceof Error ? err.message : "The node list could not be loaded.");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [token, refreshToken]);

  const nodes = useMemo(() => overview?.nodes ?? [], [overview]);
  const filtered = useMemo(() => {
    const needle = query.trim().toLowerCase();
    if (!needle) return nodes;
    return nodes.filter((node) =>
      [node.name, node.device_id, node.ward_label, node.village].join(" ").toLowerCase().includes(needle)
    );
  }, [nodes, query]);

  useEffect(() => {
    if (!nodes.length) return;
    if (selectedId && nodes.some((node) => node.device_id === selectedId)) return;
    const preferred = nodes.find((node) => node.device_id === deviceId) ?? nodes[0];
    setSelectedId(preferred.device_id);
  }, [nodes, selectedId, deviceId]);

  const selected = nodes.find((node) => node.device_id === selectedId) ?? null;
  const selectedWard = selected?.ward ?? "";
  const selectedVillage = selected?.village ?? "";
  const selectedName = selected?.name ?? "";

  useEffect(() => {
    if (!selectedId) return;
    setWard(selectedWard);
    setVillage(selectedVillage);
    setName(selectedName);
    setSaveError("");
  }, [selectedId, selectedWard, selectedVillage, selectedName]);

  useEffect(() => {
    if (!selected) return;
    setDemoOn(Boolean(selected.indoor_demo));
    setDemoHeight(String(selected.demo_height_cm ?? 30));
    setDemoWatch(String(selected.demo_watch_cm ?? 10));
    setDemoDanger(String(selected.demo_danger_cm ?? 5));
    setDemoWindow(String(selected.demo_rate_window_minutes ?? 2));
  }, [selected]);

  const choose = (id: string) => {
    setSelectedId(id);
    onDeviceChange(id);
  };

  const saveAssociation = async (event: FormEvent) => {
    event.preventDefault();
    if (!selected || !canEdit) return;
    setSaving(true);
    setSaveError("");
    try {
      const updated = await api.updateMonitoringNode(token, selected.device_id, {
        name,
        ward: ward === "" || ward === "ward_1" ? "ward_1" : ward,
        village,
      });
      setOverview((current) =>
        current
          ? { ...current, nodes: current.nodes.map((node) => (node.device_id === updated.device_id ? updated : node)) }
          : current
      );
    } catch (err) {
      setSaveError(err instanceof Error ? err.message : "The ward could not be saved.");
    } finally {
      setSaving(false);
    }
  };

  useEffect(() => {
    if (!isAdmin) return;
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
  }, [isAdmin, token]);

  const createStation = async (event: FormEvent) => {
    event.preventDefault();
    setSetupSaving(true);
    setSetupError("");
    setIssuedKey("");
    try {
      const created = await api.createMonitoringNode(token, {
        device_id: setupId.trim(),
        name: setupName.trim(),
        village: setupVillage.trim(),
        is_simulated: setupSimulated,
        indoor_demo: setupDemo,
        demo_height_cm: 30,
        demo_watch_cm: 10,
        demo_danger_cm: 5,
        ward: setupSimulated ? "" : setupOutside ? "other" : "ward_1",
        provision_node_key: setupKey,
      });
      setOverview((current) =>
        current
          ? {
              ...current,
              nodes: [created.node, ...current.nodes.filter((node) => node.device_id !== created.node.device_id)],
            }
          : current
      );
      setSelectedId(created.node.device_id);
      onDeviceChange(created.node.device_id);
      setIssuedKey(created.node_key || "");
      setSetupId("");
      setSetupName("");
      setSetupVillage("");
      setSetupSimulated(false);
      setSetupOutside(false);
      setSetupKey(false);
      setSetupDemo(false);
    } catch (err) {
      setSetupError(err instanceof Error ? err.message : "The station could not be created.");
    } finally {
      setSetupSaving(false);
    }
  };

  const saveDemo = async (event: FormEvent) => {
    event.preventDefault();
    if (!selected) return;
    setSaving(true);
    setSaveError("");
    try {
      const updated = await api.updateMonitoringNode(token, selected.device_id, {
        indoor_demo: demoOn,
        demo_height_cm: Number(demoHeight),
        demo_watch_cm: Number(demoWatch),
        demo_danger_cm: Number(demoDanger),
        demo_rate_window_minutes: Number(demoWindow),
      });
      setOverview((current) =>
        current
          ? { ...current, nodes: current.nodes.map((node) => (node.device_id === updated.device_id ? updated : node)) }
          : current
      );
    } catch (err) {
      setSaveError(err instanceof Error ? err.message : "The Indoor bucket profile could not be saved.");
    } finally {
      setSaving(false);
    }
  };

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

  const counts = overview?.counts;

  return (
    <div className="eoc-page nodes-page">
      <header className="eoc-page-header">
        <div>
          <span className="eoc-eyebrow">STATIONS · GPS</span>
          <h1 className="eoc-page-title">Monitoring Nodes</h1>
          <p className="nodes-lead">
            Project site: Chadereka Ward 1. Each marker is a GPS fix from that station.
            A station with no fix stays in the list and is not given a position.
            {overview?.project_site ? ` Configured site: ${overview.project_site.label}.` : ""}
          </p>
        </div>
      </header>

      {offline ? (
        <div className="eoc-banner banner-warning" role="status">
          <TriangleAlert size={18} />
          <span>This browser is offline. New map tiles and node updates cannot load until the connection returns.</span>
        </div>
      ) : null}
      {tilesFailed ? (
        <div className="eoc-banner banner-warning" role="status">
          <TriangleAlert size={18} />
          <span>Map tiles failed to load. Pan and zoom still work, and every station remains in the list.</span>
        </div>
      ) : null}
      {error ? (
        <div className="eoc-banner banner-warning" role="alert">
          <TriangleAlert size={18} />
          <span>{error}</span>
        </div>
      ) : null}

      {isAdmin ? (
        <section className="eoc-panel nodes-admin-panel" aria-label="Station setup">
          <div className="eoc-panel-header">
            <div>
              <span className="panel-kicker">Admin</span>
              <h2>Set up a station</h2>
            </div>
            <button type="button" className="btn btn-secondary" onClick={() => setSetupOpen((open) => !open)}>
              {setupOpen ? "Close setup" : "New station"}
            </button>
          </div>
          {setupOpen ? (
            <form className="nodes-setup-form" onSubmit={createStation}>
              <label>
                Device id
                <input value={setupId} onChange={(event) => setSetupId(event.target.value)} maxLength={100} required autoComplete="off" />
              </label>
              <label>
                Name
                <input value={setupName} onChange={(event) => setSetupName(event.target.value)} maxLength={150} />
              </label>
              <label>
                Village
                <input value={setupVillage} onChange={(event) => setSetupVillage(event.target.value)} maxLength={100} />
              </label>
              <label>
                Kind
                <select value={setupSimulated ? "simulated" : "real"} onChange={(event) => setSetupSimulated(event.target.value === "simulated")}>
                  <option value="real">Real station · Chadereka Ward 1</option>
                  <option value="simulated">Simulated · not sent by SMS</option>
                </select>
              </label>
              <p className="nodes-note">
                This form stores the station identity only. A map marker appears after the station reports a GPS fix. Water level is not entered here.
              </p>
              {!setupSimulated ? (
                <label className="nodes-check">
                  <input type="checkbox" checked={setupOutside} onChange={(event) => setSetupOutside(event.target.checked)} />
                  Store this station as outside Chadereka Ward 1
                </label>
              ) : null}
              <label className="nodes-check">
                <input type="checkbox" checked={setupDemo} onChange={(event) => setSetupDemo(event.target.checked)} />
                Indoor bucket, 30 cm container
              </label>
              <label className="nodes-check">
                <input type="checkbox" checked={setupKey} onChange={(event) => setSetupKey(event.target.checked)} />
                Issue a one-time station key
              </label>
              <button type="submit" className="btn btn-primary" disabled={setupSaving}>
                {setupSaving ? "Saving…" : "Create station"}
              </button>
              {setupError ? <p role="alert">{setupError}</p> : null}
              {issuedKey ? (
                <p role="status">
                  Station key, shown once: <code>{issuedKey}</code>. It is stored only as a hash. Copy it now.
                </p>
              ) : null}
            </form>
          ) : null}
          <form className="nodes-setup-form" onSubmit={saveDuty}>
            <h3>Chadereka Ward 1 duty contacts</h3>
            <p className="nodes-note">These people receive the staff notice. They are not the public warning list. Leave a row blank to keep it unchanged.</p>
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
      ) : null}

      <div className="node-counts" aria-label="Station counts">
        <span><strong>{counts?.reporting ?? 0}</strong> Reporting</span>
        <span><strong>{counts?.stale ?? 0}</strong> Stale</span>
        <span><strong>{counts?.alert ?? 0}</strong> Alert</span>
        <span><strong>{counts?.silent ?? 0}</strong> No contact</span>
        <span><strong>{counts?.simulated ?? 0}</strong> Simulated</span>
      </div>
      <p className="nodes-count-note">
        Alert can overlap stale. A missing or insufficient rate is unknown, not normal.
        {overview ? ` A reading older than ${overview.stale_after_minutes} minutes is stale.` : ""}
      </p>

      <div className="nodes-layout">
        <section className="nodes-list-card" aria-label="Stations">
          <label className="nodes-search">
            <Search size={16} aria-hidden="true" />
            <input
              type="search"
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              placeholder="Search name, id, or ward"
              aria-label="Search stations"
            />
          </label>
          {loading && !overview ? <p className="nodes-empty">Loading monitoring nodes…</p> : null}
          {!loading && !error && nodes.length === 0 ? (
            <p className="nodes-empty">
              No monitoring nodes yet. The physical station appears here after it posts a reading. This page does not invent a position.
            </p>
          ) : null}
          {!loading && nodes.length > 0 && filtered.length === 0 ? (
            <p className="nodes-empty">No station matches that search.</p>
          ) : null}
          <ul className="nodes-list">
            {filtered.map((node) => {
              const selectedRow = node.device_id === selectedId;
              return (
                <li key={node.device_id}>
                  <button
                    type="button"
                    className={`node-row ${selectedRow ? "is-selected" : ""}`}
                    onClick={() => choose(node.device_id)}
                    aria-current={selectedRow ? "true" : undefined}
                  >
                    <span className="node-row-title">
                      <MapPin size={15} aria-hidden="true" />
                      {node.name}
                      {node.is_simulated ? <em className="sim-flag">Simulated</em> : null}
                    </span>
                    <span className="node-row-id">{node.device_id}</span>
                    <span className="node-row-badges">
                      <em className={`node-pill tone-${node.contact}`}>{contactLabel(node.contact)}</em>
                      <em className={`node-pill tone-${node.alert_state === "alert" ? node.alert_level : "unknown"}`}>
                        {levelLabel(node.alert_level)}
                      </em>
                      <em className="node-pill">{node.gps.label}</em>
                    </span>
                  </button>
                </li>
              );
            })}
          </ul>
        </section>

        <section className="nodes-map-card" aria-label="Station map">
          <NodeMap
            nodes={filtered}
            selectedId={selectedId}
            onSelect={choose}
            onOpen={(id) => {
              choose(id);
              onOpenOverview?.(id);
            }}
            onTileError={() => setTilesFailed(true)}
            onTileLoad={() => setTilesFailed(false)}
          />
          <p className="nodes-attribution">
            Map tiles © OpenStreetMap contributors. The opening view of Zimbabwe is only the camera.
            It is not a station. Tiles are from the OpenStreetMap standard layer. Their use policy asks for this attribution and for light traffic.
          </p>
          {nodes.length > 0 && nodes.every((node) => !node.map_point) ? (
            <p className="nodes-empty">No station has a GPS fix, so the map has no marker.</p>
          ) : null}
        </section>

        <section className="nodes-detail-card" aria-live="polite">
          {!selected ? (
            <p className="nodes-empty">Select a station to see its latest reading.</p>
          ) : (
            <>
              <header className="nodes-detail-head">
                <div>
                  <h2>{selected.name}</h2>
                  <p>{selected.device_id}</p>
                </div>
                {selected.is_simulated ? <strong className="sim-banner">Simulated — not a field node</strong> : null}
              </header>
              <dl className="nodes-facts">
                <div>
                  <dt>Water level</dt>
                  <dd>
                    {(() => {
                      const level = history.length ? history[history.length - 1].water_level_cm : selected.water_level_cm;
                      if (level == null) return history.length ? "No echo" : "No water reading";
                      return `${level.toFixed(1)} cm`;
                    })()}
                  </dd>
                </div>
                <div>
                  <dt>Rate of rise</dt>
                  <dd>
                    {selected.rate_cm_per_min == null
                      ? "Not calculated"
                      : `${selected.rate_cm_per_min.toFixed(3)} cm/min`}
                  </dd>
                </div>
                <div>
                  <dt>Alert level</dt>
                  <dd>
                    <span className={`node-pill tone-${selected.alert_state === "alert" ? selected.alert_level : "unknown"}`}>
                      <Radio size={13} aria-hidden="true" /> {levelLabel(selected.alert_level)}
                    </span>
                  </dd>
                </div>
                <div>
                  <dt>Contact</dt>
                  <dd>
                    {contactLabel(selected.contact)}
                    {selected.reading_age_minutes != null ? ` · ${selected.reading_age_minutes} min ago` : ""}
                  </dd>
                </div>
                <div>
                  <dt>GPS</dt>
                  <dd>
                    {selected.gps.label}
                    {selected.gps.lat != null && selected.gps.lng != null
                      ? ` · ${selected.gps.lat.toFixed(5)}, ${selected.gps.lng.toFixed(5)}`
                      : ""}
                    {selected.gps.is_last_known ? " · last known, not a live fix" : ""}
                  </dd>
                </div>
                <div>
                  <dt>Fix time</dt>
                  <dd>{selected.gps.fix_at ? formatWhen(selected.gps.fix_at) : "No fix time"}</dd>
                </div>
                <div>
                  <dt>Last reading</dt>
                  <dd>{formatWhen(history.length ? history[history.length - 1].recorded_at : selected.last_reading_at)}</dd>
                </div>
                <div>
                  <dt>Satellites</dt>
                  <dd>{selected.gps.satellites == null ? "Not reported" : selected.gps.satellites}</dd>
                </div>
              </dl>
              <p className="nodes-note">{selected.association_note}</p>
              <p className="nodes-note">{selected.decision_explanation}</p>
              {selected.corroboration_reason ? <p className="nodes-note">{selected.corroboration_reason}</p> : null}
              <p className="nodes-note">{selected.hardware_note}</p>
              <p className="nodes-thresholds">
                Rate rule: normal below 0.2 cm/min, moderate from 0.2 and below 0.5, high at 0.5 and above.
                Distinct registered reporters in 12 hours are counted beside that band. The count does not change it.
              </p>
              {canEdit && !selected.is_simulated ? (
                <form className="nodes-ward-form" onSubmit={saveAssociation}>
                  <h3>Ward link</h3>
                  <label>
                    Name
                    <input value={name} onChange={(event) => setName(event.target.value)} maxLength={150} />
                  </label>
                  <p className="nodes-note">
                    {ward === "other"
                      ? "This station is stored outside Chadereka Ward 1 and is excluded from Ward 1 warnings."
                      : ward && ward !== "ward_1"
                        ? `Stored ward “${ward}” was not recognised, so it was left unchanged.`
                        : "Project site: Chadereka Ward 1. A blank real station uses this site. Simulated stations are not sent to live recipients."}
                  </p>
                  {ward && ward !== "ward_1" ? (
                    <button type="button" className="btn btn-secondary" onClick={() => setWard("ward_1")}>
                      Use Chadereka Ward 1
                    </button>
                  ) : null}
                  <label>
                    Village
                    <input value={village} onChange={(event) => setVillage(event.target.value)} maxLength={100} />
                  </label>
                  <button type="submit" className="btn btn-primary" disabled={saving}>
                    {saving ? "Saving…" : "Save ward"}
                  </button>
                  {saveError ? <p role="alert">{saveError}</p> : null}
                </form>
              ) : null}
              {history[history.length - 1]?.buzzer_active === true ||
              history[history.length - 1]?.data_quality_flags?.buzzer_active === true ? (
                <div className="eoc-banner banner-warning" role="status">Local buzzer alarm ringing</div>
              ) : null}
              {isAdmin ? (
                <form className="nodes-ward-form" onSubmit={saveDemo}>
                  <h3>Indoor bucket</h3>
                  <p className="nodes-note">
                    Scale, headroom lines, a short rate window, and a 2 second refresh. Water level, rain, and the buzzer come from this station's readings.
                  </p>
                  <label className="nodes-check">
                    <input type="checkbox" checked={demoOn} onChange={(event) => setDemoOn(event.target.checked)} />
                    Indoor bucket
                  </label>
                  <label>
                    Container height cm
                    <input value={demoHeight} onChange={(event) => setDemoHeight(event.target.value)} inputMode="decimal" />
                  </label>
                  <label>
                    Watch, cm from sensor
                    <input value={demoWatch} onChange={(event) => setDemoWatch(event.target.value)} inputMode="decimal" />
                  </label>
                  <label>
                    Danger, cm from sensor
                    <input value={demoDanger} onChange={(event) => setDemoDanger(event.target.value)} inputMode="decimal" />
                  </label>
                  <label>
                    Rate window, minutes
                    <input value={demoWindow} onChange={(event) => setDemoWindow(event.target.value)} inputMode="decimal" />
                  </label>
                  <button type="submit" className="btn btn-secondary" disabled={saving}>
                    {saving ? "Saving…" : "Save Indoor bucket"}
                  </button>
                </form>
              ) : null}
              <h3 className="nodes-history-title">Water level for this station</h3>
              <LiveReadingsStatus paused={liveHistory.paused} updatedAt={liveHistory.updatedAt} pollMs={liveHistory.pollMs} />
              {historyLoading ? <p className="nodes-empty">Loading this station's history…</p> : null}
              {historyError ? <p className="nodes-empty" role="alert">{historyError}</p> : null}
              {!historyLoading && !historyError ? (
                <HydroChart
                  readings={selected?.indoor_demo ? recentChartReadings(history, DEMO_CHART_MINUTES) : history}
                  scale={chartScaleFor(selected)}
                />
              ) : null}
            </>
          )}
        </section>
      </div>
    </div>
  );
}
