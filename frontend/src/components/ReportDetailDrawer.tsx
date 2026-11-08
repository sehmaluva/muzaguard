import { useEffect, useRef } from "react";
import { X } from "lucide-react";
import { AudioPlayerWidget } from "./AudioPlayerWidget";
import { ReportAttachment } from "./ReportAttachment";
import { IksReport } from "../types";
import { formatHarare } from "../time/harare";

interface ReportDetailDrawerProps {
  token: string;
  report: IksReport | null;
  loading: boolean;
  error: string;
  onClose: () => void;
  onOpenImage: (src: string, caption?: string, title?: string) => void;
}

export function ReportDetailDrawer({ report, loading, error, onClose, token, onOpenImage }: ReportDetailDrawerProps) {
  const closeRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    closeRef.current?.focus();
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [onClose]);

  const effect = report?.effect;
  const submitted = formatHarare(report?.submitted_at);
  const received = formatHarare(report?.created_at);

  return (
    <div className="report-drawer-root">
      <button type="button" className="report-drawer-backdrop" aria-label="Close report details" onClick={onClose} />
      <aside className="report-drawer" role="dialog" aria-modal="true" aria-labelledby="report-detail-title">
        <header className="report-drawer-head">
          <div>
            <p className="panel-kicker">Community report</p>
            <h2 id="report-detail-title">{report ? `Report ${report.id}` : "Report"}</h2>
          </div>
          <button ref={closeRef} type="button" className="icon-btn" onClick={onClose} aria-label="Close report details">
            <X size={18} />
          </button>
        </header>
        {loading ? <p className="nodes-empty">Loading report details…</p> : null}
        {error ? <p className="nodes-empty" role="alert">{error}</p> : null}
        {report && !loading ? (
          <div className="report-drawer-body">
            <p className="report-description">{report.raw_message || report.notes || "No description was stored."}</p>
            <dl className="report-detail-grid">
              <div>
                <dt>Sign</dt>
                <dd>{report.indicator?.name_en || "Unclassified"}</dd>
              </div>
              <div>
                <dt>Confidence</dt>
                <dd>{report.confidence}</dd>
              </div>
              <div>
                <dt>Review</dt>
                <dd>{report.audio_review === "awaiting" ? "Voice note awaiting review" : report.indicator ? "Classified" : "Not classified"}</dd>
              </div>
              <div>
                <dt>Ward</dt>
                <dd>{report.ward || "Not stored"}</dd>
              </div>
              <div>
                <dt>Channel</dt>
                <dd>{report.source}</dd>
              </div>
              <div>
                <dt>Reporter</dt>
                <dd>
                  {report.reporter_phone_masked
                    || (report.reporter_phone_protected ? "Registered identity on file" : "No registered identity")}
                </dd>
              </div>
              <div>
                <dt>Sent</dt>
                <dd>{submitted || "No send time was provided"}</dd>
              </div>
              <div>
                <dt>Received</dt>
                <dd>{received || "Received time is missing"}</dd>
              </div>
            </dl>
            {(report.media_files || []).map((file) => (
              <ReportAttachment
                key={file.id}
                token={token}
                file={file}
                caption={report.media_caption}
                title={file.kind === "audio" ? "Voice note" : "Photo"}
                onOpenImage={onOpenImage}
              />
            ))}
            {report.media_type === "audio" && (report.media_files || []).length === 0 && report.media_url ? (
              <AudioPlayerWidget src={report.media_url} title="Voice note" caption={report.media_caption} />
            ) : null}
            <section className="report-effect">
              <h3>Support now</h3>
              <p>{effect?.summary || "Support has not been loaded."}</p>
              <p className="report-effect-label">{effect?.current_eligibility === "counts" ? "Qualifies for the support count now" : "Does not qualify for the support count now"}</p>
              {(effect?.blocking_reasons || []).map((reason) => (
                <p key={reason.code}>{reason.text}</p>
              ))}
              {(effect?.notes || []).map((note) => (
                <p key={note.code}>{note.text}</p>
              ))}
            </section>
            <section className="report-effect">
              <h3>Saved decisions</h3>
              {effect && effect.historical.length === 0 ? (
                <p>No saved decision names this report. That is not the same as saying it changed an alert.</p>
              ) : null}
              {(effect?.historical || []).map((row) => (
                <p key={`${row.device_id}-${row.evaluated_at}`}>
                  {row.device_id}: sensor {row.sensor_level || "unknown"} to {row.resulting_level || "unknown"}.{" "}
                  {row.rule_note || (row.step_applied ? "Historical rule: the level was raised. That rule is no longer used." : "Evidence only. The sensor level was not adjusted.")}{" "}
                  Evaluated {formatHarare(row.evaluated_at)}.
                </p>
              ))}
            </section>
          </div>
        ) : null}
      </aside>
    </div>
  );
}
