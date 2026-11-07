import { FormEvent, useEffect, useMemo, useState } from "react";
import {
  CheckCircle2,
  Eye,
  MapPin,
  MessageSquare,
  PlusCircle,
  RotateCcw,
  Search,
} from "lucide-react";
import { AudioPlayerWidget } from "../components/AudioPlayerWidget";
import { ImageLightboxModal } from "../components/ImageLightboxModal";
import { ReportAttachment } from "../components/ReportAttachment";
import { ReportDetailDrawer } from "../components/ReportDetailDrawer";
import { formatHarare } from "../time/harare";
import { StatusBadge } from "../components/StatusBadge";
import { Pagination } from "../components/Pagination";
import { api } from "../services/api";
import { IksCorroboration, IksReport, Indicator } from "../types";

interface IksPageProps {
  token: string;
  reports: IksReport[];
  indicators: Indicator[];
  corroboration: IksCorroboration | null;
  canReport: boolean;
  unreadCount: number;
  onRefresh: () => Promise<void>;
}

function reportSigns(report: IksReport): Indicator[] {
  if (report.matched_indicators && report.matched_indicators.length > 0) {
    return report.matched_indicators;
  }
  return report.indicator ? [report.indicator] : [];
}

function signLabel(indicator: Indicator, language: "en" | "sn") {
  return language === "sn" ? indicator.name_sn || indicator.name_en : indicator.name_en || indicator.name_sn;
}

type IksTab = "reports" | "record" | "register";

export const IksPage: React.FC<IksPageProps> = ({
  token,
  reports,
  indicators,
  corroboration,
  canReport,
  unreadCount,
  onRefresh,
}) => {
  const [activeTab, setActiveTab] = useState<IksTab>("reports");

  // Filters
  const [searchQuery, setSearchQuery] = useState("");
  const [selectedSource, setSelectedSource] = useState<string>("all");
  const [selectedMedia, setSelectedMedia] = useState<string>("all");
  const [selectedCategory, setSelectedCategory] = useState<string>("all");
  const [selectedIndicator, setSelectedIndicator] = useState<string>("all");
  const [minConfidence, setMinConfidence] = useState<number>(0);
  const [iksLanguage, setIksLanguage] = useState<"en" | "sn">("en");

  // Pagination state
  const [reportPage, setReportPage] = useState<number>(1);
  const [reportPageSize, setReportPageSize] = useState<number>(15);

  // Lightbox modal state
  const [detail, setDetail] = useState<IksReport | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailError, setDetailError] = useState("");
  const [lightboxData, setLightboxData] = useState<{
    isOpen: boolean;
    imageUrl: string;
    caption?: string;
    title?: string;
    meta?: string;
  }>({
    isOpen: false,
    imageUrl: "",
  });

  // Record Form state
  const [formCode, setFormCode] = useState(indicators[0]?.code ?? "river_muddy");
  const [formConfidence, setFormConfidence] = useState(4);
  const [formLat, setFormLat] = useState("-16.400");
  const [formLng, setFormLng] = useState("31.050");
  const [formNotes, setFormNotes] = useState("");
  const [formMediaType, setFormMediaType] = useState("none");
  const [formMediaUrl, setFormMediaUrl] = useState("");
  const [formSaving, setFormSaving] = useState(false);
  const [formSuccess, setFormSuccess] = useState("");
  const [formError, setFormError] = useState("");

  // Filtered reports
  const filteredReports = useMemo(() => {
    return reports.filter((r) => {
      // Source filter
      if (selectedSource !== "all" && r.source !== selectedSource) return false;

      // Media filter
      if (selectedMedia === "image" && r.media_type !== "image") return false;
      if (selectedMedia === "audio" && r.media_type !== "audio") return false;
      if (selectedMedia === "none" && r.media_type !== "none") return false;

      const signs = reportSigns(r);

      // Category filter
      if (selectedCategory !== "all" && !signs.some((sign) => sign.category === selectedCategory)) return false;

      if (selectedIndicator === "unclassified" && signs.length > 0) return false;
      if (selectedIndicator !== "all" && selectedIndicator !== "unclassified") {
        if (!signs.some((sign) => sign.code === selectedIndicator)) return false;
      }

      // Confidence
      if (minConfidence > 0 && r.confidence < minConfidence) return false;

      // Search query
      if (searchQuery.trim()) {
        const q = searchQuery.toLowerCase();
        const matchIndicator = signs.some(
          (sign) =>
            sign.code.toLowerCase().includes(q) ||
            sign.name_en.toLowerCase().includes(q) ||
            sign.name_sn.toLowerCase().includes(q)
        );
        const matchNotes = r.notes?.toLowerCase().includes(q);
        const matchCaption = r.media_caption?.toLowerCase().includes(q);
        const matchRaw = r.raw_message?.toLowerCase().includes(q);
        return matchIndicator || matchNotes || matchCaption || matchRaw;
      }

      return true;
    });
  }, [reports, selectedSource, selectedMedia, selectedCategory, selectedIndicator, minConfidence, searchQuery]);

  useEffect(() => {
    setReportPage(1);
  }, [searchQuery, selectedSource, selectedMedia, selectedCategory, selectedIndicator, minConfidence]);

  const paginatedReports = useMemo(() => {
    const start = (reportPage - 1) * reportPageSize;
    return filteredReports.slice(start, start + reportPageSize);
  }, [filteredReports, reportPage, reportPageSize]);

  const handleSaveReport = async (e: FormEvent) => {
    e.preventDefault();
    setFormSaving(true);
    setFormSuccess("");
    setFormError("");

    try {
      await api.createReport(token, {
        indicator_code: formCode,
        confidence: formConfidence,
        location: { lat: parseFloat(formLat), lng: parseFloat(formLng) },
        notes: formNotes,
        media_type: formMediaType !== "none" ? formMediaType : undefined,
        media_url: formMediaUrl.trim() || undefined,
        media_caption: formNotes || undefined,
      });

      setFormSuccess("Community observation successfully recorded into ward register.");
      setFormNotes("");
      setFormMediaUrl("");
      await onRefresh();
    } catch (err) {
      setFormError(err instanceof Error ? err.message : "Failed to save report.");
    } finally {
      setFormSaving(false);
    }
  };

  const resetFilters = () => {
    setSearchQuery("");
    setSelectedSource("all");
    setSelectedMedia("all");
    setSelectedCategory("all");
    setSelectedIndicator("all");
    setMinConfidence(0);
  };

  const indicatorCounts = useMemo(() => {
    const counts = new Map<string, number>();
    let unclassified = 0;
    reports.forEach((report) => {
      const signs = reportSigns(report);
      if (signs.length === 0) {
        unclassified += 1;
        return;
      }
      signs.forEach((sign) => counts.set(sign.code, (counts.get(sign.code) || 0) + 1));
    });
    return { counts, unclassified };
  }, [reports]);

  const openReport = async (report: IksReport) => {
    setDetail(report);
    setDetailError("");
    setDetailLoading(true);
    try {
      const opened = await api.markReportRead(token, report.id);
      setDetail(opened);
      if (!report.read_at) await onRefresh();
    } catch (err) {
      setDetailError(err instanceof Error ? err.message : "The report details could not be loaded.");
    } finally {
      setDetailLoading(false);
    }
  };

  const formatDate = (isoString?: string) => {
    if (!isoString) return "—";
    const d = new Date(isoString);
    return d.toLocaleString("en-GB", {
      day: "2-digit",
      month: "short",
      hour: "2-digit",
      minute: "2-digit",
    });
  };

  return (
    <div className="eoc-page">
      {/* Lightbox modal for photos */}
      <ImageLightboxModal
        isOpen={lightboxData.isOpen}
        onClose={() => setLightboxData((prev) => ({ ...prev, isOpen: false }))}
        imageUrl={lightboxData.imageUrl}
        caption={lightboxData.caption}
        title={lightboxData.title}
        meta={lightboxData.meta}
      />

      {/* Page Header */}
      <header className="eoc-page-header">
        <div>
          <span className="eoc-eyebrow">COMMUNITY EARLY WARNING INTELLIGENCE</span>
          <h1 className="eoc-page-title">Indigenous Knowledge Systems (IKS)</h1>
        </div>
        <div className="eoc-header-controls">
          <div className="eoc-pill-tabs">
            <button
              type="button"
              className={`pill-tab ${iksLanguage === "en" ? "active" : ""}`}
              onClick={() => setIksLanguage("en")}
              title="View IKS in English"
            >
              English
            </button>
            <button
              type="button"
              className={`pill-tab ${iksLanguage === "sn" ? "active" : ""}`}
              onClick={() => setIksLanguage("sn")}
              title="Ona zviratidzo zveChiShona"
            >
              ChiShona
            </button>
          </div>
          <div className="eoc-pill-tabs">
            <button
              type="button"
              className={`pill-tab ${activeTab === "reports" ? "active" : ""}`}
              onClick={() => setActiveTab("reports")}
            >
              Reports ({reports.length}
              {unreadCount > 0 ? ` · ${unreadCount} unread` : ""})
            </button>
            <button
              type="button"
              className={`pill-tab ${activeTab === "record" ? "active" : ""}`}
              onClick={() => setActiveTab("record")}
            >
              <PlusCircle size={14} style={{ display: "inline", marginRight: 4, verticalAlign: "-2px" }} />
              Log Field Report
            </button>
            <button
              type="button"
              className={`pill-tab ${activeTab === "register" ? "active" : ""}`}
              onClick={() => setActiveTab("register")}
            >
              Signs Register ({indicators.length})
            </button>
          </div>
        </div>
      </header>

      {/* Corroboration Summary Banner */}
      {corroboration ? (
        <section className={`eoc-panel iks-summary priority-${corroboration.priority}`} aria-label="Corroboration summary">
          <div className="iks-summary-grid">
            <div>
              <span className="panel-kicker">Status</span>
              <strong className={`iks-priority-pill pill-${corroboration.priority}`}>{corroboration.priority}</strong>
            </div>
            <div>
              <span className="panel-kicker">Window</span>
              <strong>{corroboration.window_hours || 12} hours</strong>
            </div>
            <div>
              <span className="panel-kicker">Reports received</span>
              <strong className="iks-summary-count">{corroboration.report_count}</strong>
            </div>
            <div>
              <span className="panel-kicker">Distinct reporters</span>
              <strong className="iks-summary-count">{corroboration.qualifying_reporter_count ?? corroboration.qualifying_report_count ?? 0}</strong>
            </div>
          </div>
          <p className="iks-summary-reason">{corroboration.reason}</p>
        </section>
      ) : null}

      {/* Tab 1: Community Reports Stream */}
      {activeTab === "reports" ? (
        <div className="eoc-panel">
          {/* Filter Toolbar */}
          <div className="eoc-filter-bar">
            <div className="search-box">
              <Search size={15} className="search-icon" />
              <input
                type="text"
                placeholder="Search indicators, notes, transcriptions…"
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                className="eoc-input search-input"
              />
            </div>

            <div className="filter-group">
              <label htmlFor="source-filter">Channel:</label>
              <select
                id="source-filter"
                value={selectedSource}
                onChange={(e) => setSelectedSource(e.target.value)}
                className="eoc-select"
              >
                <option value="all">All Channels</option>
                <option value="whatsapp">WhatsApp (Meta Cloud API)</option>
                <option value="ussd">USSD (*384#)</option>
                <option value="focal_person">Focal Person</option>
              </select>
            </div>

            <div className="filter-group">
              <label htmlFor="media-filter">Media:</label>
              <select
                id="media-filter"
                value={selectedMedia}
                onChange={(e) => setSelectedMedia(e.target.value)}
                className="eoc-select"
              >
                <option value="all">All Modalities</option>
                <option value="image">Photos Only</option>
                <option value="audio">Voice Notes Only</option>
                <option value="none">Text Only</option>
              </select>
            </div>

            <div className="filter-group">
              <label htmlFor="category-filter">Sign Category:</label>
              <select
                id="category-filter"
                value={selectedCategory}
                onChange={(e) => setSelectedCategory(e.target.value)}
                className="eoc-select"
              >
                <option value="all">All Categories</option>
                <option value="insects">Insects</option>
                <option value="animals">Animals</option>
                <option value="weather">Weather</option>
                <option value="plants">Plant Phenology</option>
                <option value="cosmological">Cosmological</option>
              </select>
            </div>

            <div className="filter-group">
              <label htmlFor="conf-filter">Min Confidence:</label>
              <select
                id="conf-filter"
                value={minConfidence}
                onChange={(e) => setMinConfidence(Number(e.target.value))}
                className="eoc-select"
              >
                <option value={0}>Any</option>
                <option value={3}>3+ (Moderate)</option>
                <option value={4}>4+ (Strong)</option>
                <option value={5}>5 (Maximum)</option>
              </select>
            </div>

            <div className="filter-group">
              <label htmlFor="indicator-filter">Matched sign:</label>
              <select
                id="indicator-filter"
                value={selectedIndicator}
                onChange={(e) => setSelectedIndicator(e.target.value)}
                className="eoc-select"
              >
                <option value="all">All signs</option>
                <option value="unclassified">Unclassified ({indicatorCounts.unclassified})</option>
                {indicators.map((indicator) => (
                  <option key={indicator.code} value={indicator.code}>
                    {signLabel(indicator, iksLanguage)} ({indicatorCounts.counts.get(indicator.code) || 0})
                  </option>
                ))}
              </select>
            </div>

            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={resetFilters}
              title="Reset all filters"
            >
              <RotateCcw size={13} />
              <span>Reset</span>
            </button>
          </div>

          {/* Results Counter */}
          <div className="iks-indicator-chips" role="toolbar" aria-label="Group reports by sign">
            <button
              type="button"
              className={`iks-chip ${selectedIndicator === "all" ? "active" : ""}`}
              onClick={() => setSelectedIndicator("all")}
            >
              All
            </button>
            <button
              type="button"
              className={`iks-chip ${selectedIndicator === "unclassified" ? "active" : ""}`}
              onClick={() => setSelectedIndicator("unclassified")}
            >
              Unclassified ({indicatorCounts.unclassified})
            </button>
            {indicators.map((indicator) => (
              <button
                key={indicator.code}
                type="button"
                className={`iks-chip ${selectedIndicator === indicator.code ? "active" : ""}`}
                onClick={() => setSelectedIndicator(indicator.code)}
              >
                {signLabel(indicator, iksLanguage)} ({indicatorCounts.counts.get(indicator.code) || 0})
              </button>
            ))}
          </div>

          <div className="filter-results-info">
            Showing <strong>{filteredReports.length}</strong> of {reports.length} incoming observations
            {unreadCount > 0 ? (
              <span>
                {" "}
                · <strong>{unreadCount}</strong> unread
              </span>
            ) : null}
          </div>

          {/* Reports Table */}
          {filteredReports.length === 0 ? (
            <div className="empty-state">
              <MessageSquare size={32} className="empty-icon" />
              <h3>No matching community reports</h3>
              <p>Adjust your search criteria or clear the filters above.</p>
              <button type="button" className="btn btn-secondary btn-sm" onClick={resetFilters}>
                Clear filters
              </button>
            </div>
          ) : (
            <div className="table-responsive">
              <table className="eoc-table">
                <thead>
                  <tr>
                    <th>Reported</th>
                    <th>Channel</th>
                    <th>Indigenous Sign (Shona / English)</th>
                    <th>Confidence</th>
                    <th>Media & Content</th>
                    <th>Location</th>
                    <th>Notes & Hash</th>
                  </tr>
                </thead>
                <tbody>
                  {paginatedReports.map((report) => {
                    const signs = reportSigns(report);
                    const primary = signs[0];
                    const storedMedia = report.media_files ?? [];
                    const externalMedia = (report.media_url || "").startsWith("http");
                    return (
                    <tr
                      key={report.id}
                      className={report.read_at ? undefined : "row-unread"}
                      tabIndex={0}
                      role="button"
                      aria-label={`Open report ${report.id}`}
                      onClick={() => {
                        void openReport(report);
                      }}
                      onKeyDown={(event) => {
                        if (event.key === "Enter" || event.key === " ") {
                          event.preventDefault();
                          void openReport(report);
                        }
                      }}
                    >
                      <td className="cell-time">
                        <span className="time-primary">{formatHarare(report.reported_at) || formatDate(report.reported_at)}</span>
                        {report.read_at ? null : <span className="unread-flag">Unread</span>}
                      </td>

                      <td>
                        <StatusBadge type="source" value={report.source} size="sm" />
                      </td>

                      <td className="cell-indicator">
                        <div className="indicator-title-wrap">
                          {signs.length === 0 ? (
                            <strong style={{ fontSize: "0.88rem", display: "block" }}>
                              Unclassified — awaiting review
                            </strong>
                          ) : (
                            signs.map((sign) => (
                              <strong key={sign.code} style={{ fontSize: "0.88rem", display: "block" }}>
                                {signLabel(sign, iksLanguage)}
                              </strong>
                            ))
                          )}
                          <span className="category-tag">{primary?.category || "unclassified"}</span>
                          {report.raw_message ? <p className="raw-text-snippet">{report.raw_message}</p> : null}
                        </div>
                      </td>

                      <td className="cell-conf">
                        <div className="confidence-meter" title={`Confidence: ${report.confidence}/5`}>
                          {[1, 2, 3, 4, 5].map((lvl) => (
                            <span
                              key={lvl}
                              className={`conf-bar ${lvl <= report.confidence ? "active" : ""}`}
                            />
                          ))}
                          <span className="conf-num">{report.confidence}/5</span>
                        </div>
                      </td>

                      <td className="cell-media">
                        {storedMedia.map((file) => (
                          <ReportAttachment
                            key={file.id}
                            token={token}
                            file={file}
                            caption={report.media_caption || report.raw_message || report.notes}
                            title={primary ? signLabel(primary, iksLanguage) : "Unclassified observation"}
                            onOpenImage={(src, caption, title) =>
                              setLightboxData({
                                isOpen: true,
                                imageUrl: src,
                                caption,
                                title,
                                meta: `Reported via ${report.source.toUpperCase()} at ${formatDate(report.reported_at)}`,
                              })
                            }
                          />
                        ))}

                        {storedMedia.length === 0 && report.media_type === "image" && externalMedia ? (
                          <div className="photo-entry">
                            <button
                              type="button"
                              className="photo-thumb-btn"
                              onClick={(event) => {
                                event.stopPropagation();
                                setLightboxData({
                                  isOpen: true,
                                  imageUrl: report.media_url || "",
                                  caption: report.media_caption || report.notes,
                                  title: primary ? signLabel(primary, iksLanguage) : "Field photo",
                                  meta: `Reported via ${report.source.toUpperCase()} at ${formatDate(report.reported_at)}`,
                                });
                              }}
                              title="Click to zoom photo"
                            >
                              <img src={report.media_url} alt="Community report" className="photo-thumb" />
                              <span className="thumb-zoom-overlay">
                                <Eye size={12} />
                                Zoom
                              </span>
                            </button>
                            {report.media_caption ? (
                              <p className="caption-snippet">{report.media_caption}</p>
                            ) : null}
                          </div>
                        ) : null}

                        {storedMedia.length === 0 && report.media_type === "audio" && externalMedia ? (
                          <AudioPlayerWidget
                            src={report.media_url || ""}
                            caption={report.media_caption || report.notes}
                            title="Community Voice Note"
                          />
                        ) : null}

                        {report.notes && report.notes !== report.raw_message ? (
                          <div className="text-quote">{report.notes}</div>
                        ) : null}
                        {!report.raw_message && !report.notes && storedMedia.length === 0 && !externalMedia ? (
                          <div className="text-quote">No additional text provided.</div>
                        ) : null}
                      </td>

                      <td className="cell-loc">
                        <div className="loc-badge">
                          <MapPin size={12} />
                          <span>
                            {report.location?.lat.toFixed(3)}, {report.location?.lng.toFixed(3)}
                          </span>
                        </div>
                      </td>

                      <td className="cell-notes">
                        {report.notes ? <p className="notes-text">{report.notes}</p> : null}
                        {report.reporter_phone_masked ? (
                          <span className="hash-code" title="Masked reporter number">
                            {report.reporter_phone_masked}
                          </span>
                        ) : report.reporter_phone_protected ? (
                          <span className="hash-code">Reporter phone protected</span>
                        ) : (
                          <span className="hash-code">Focal Verified</span>
                        )}
                      </td>
                    </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}

          {filteredReports.length > 0 && (
            <Pagination
              currentPage={reportPage}
              totalItems={filteredReports.length}
              pageSize={reportPageSize}
              onPageChange={setReportPage}
              onPageSizeChange={setReportPageSize}
              pageSizeOptions={[10, 15, 25, 50]}
              itemLabel="community reports"
            />
          )}
        </div>
      ) : null}

      {/* Tab 2: Record Field Observation */}
      {activeTab === "record" ? (
        <div className="eoc-panel form-panel">
          <div className="eoc-panel-header">
            <div>
              <span className="panel-kicker">FIELD INTAKE</span>
              <h3>Record Focal Person Observation</h3>
              <p className="text-muted">
                Authorized field monitors log verified hydrological and biological signs observed in Chadereka Ward 1.
              </p>
            </div>
          </div>

          <div className="eoc-panel-body">
            {formSuccess ? (
              <div className="eoc-banner banner-success">
                <CheckCircle2 size={16} />
                <span>{formSuccess}</span>
              </div>
            ) : null}

            {formError ? (
              <div className="eoc-banner banner-danger">
                <span>{formError}</span>
              </div>
            ) : null}

            {canReport ? (
              <form onSubmit={handleSaveReport} className="eoc-form-grid">
                <div className="form-group full-width">
                  <label htmlFor="focal-indicator">Indigenous Sign / Indicator:</label>
                  <select
                    id="focal-indicator"
                    value={formCode}
                    onChange={(e) => setFormCode(e.target.value)}
                    className="eoc-select"
                    required
                  >
                    {indicators.map((ind) => (
                      <option key={ind.code} value={ind.code}>
                        {iksLanguage === "sn" ? ind.name_sn : ind.name_en} ({ind.category})
                      </option>
                    ))}
                  </select>
                </div>

                <div className="form-group">
                  <label htmlFor="focal-conf">Confidence Score (1 to 5):</label>
                  <input
                    id="focal-conf"
                    type="number"
                    min="1"
                    max="5"
                    value={formConfidence}
                    onChange={(e) => setFormConfidence(Number(e.target.value))}
                    className="eoc-input"
                    required
                  />
                  <span className="input-hint">1 = Weak indicator, 5 = Decisive verified sign</span>
                </div>

                <div className="form-group">
                  <label htmlFor="focal-lat">Latitude:</label>
                  <input
                    id="focal-lat"
                    type="text"
                    value={formLat}
                    onChange={(e) => setFormLat(e.target.value)}
                    className="eoc-input"
                    required
                  />
                  <span className="input-hint">Default: Chadereka Basin (-16.400)</span>
                </div>

                <div className="form-group">
                  <label htmlFor="focal-lng">Longitude:</label>
                  <input
                    id="focal-lng"
                    type="text"
                    value={formLng}
                    onChange={(e) => setFormLng(e.target.value)}
                    className="eoc-input"
                    required
                  />
                  <span className="input-hint">Default: Chadereka Basin (31.050)</span>
                </div>

                <div className="form-group">
                  <label htmlFor="focal-media-type">Attached Media Modality:</label>
                  <select
                    id="focal-media-type"
                    value={formMediaType}
                    onChange={(e) => setFormMediaType(e.target.value)}
                    className="eoc-select"
                  >
                    <option value="none">Text Only (No Media)</option>
                    <option value="image">Field Photo (URL)</option>
                    <option value="audio">Voice Audio Recording (URL)</option>
                  </select>
                </div>

                {formMediaType !== "none" ? (
                  <div className="form-group full-width">
                    <label htmlFor="focal-media-url">Media Resource URL:</label>
                    <input
                      id="focal-media-url"
                      type="url"
                      placeholder={
                        formMediaType === "image"
                          ? "https://example.com/flood-photo.jpg"
                          : "https://example.com/audio-note.ogg"
                      }
                      value={formMediaUrl}
                      onChange={(e) => setFormMediaUrl(e.target.value)}
                      className="eoc-input"
                    />
                  </div>
                ) : null}

                <div className="form-group full-width">
                  <label htmlFor="focal-notes">Observation Field Notes:</label>
                  <textarea
                    id="focal-notes"
                    rows={4}
                    value={formNotes}
                    onChange={(e) => setFormNotes(e.target.value)}
                    placeholder="Provide context, river bank conditions, community elder observations, etc."
                    className="eoc-textarea"
                  />
                </div>

                <div className="form-actions full-width">
                  <button type="submit" className="btn btn-primary" disabled={formSaving}>
                    {formSaving ? "Saving Observation…" : "Submit to IKS Register"}
                  </button>
                </div>
              </form>
            ) : (
              <p className="text-muted">
                You are signed in with read-only viewer permissions. Rescue coordinators and administrators can log focal reports.
              </p>
            )}
          </div>
        </div>
      ) : null}

      {/* Tab 3: Indicators Register */}
      {activeTab === "register" ? (
        <div className="eoc-panel">
          <div className="eoc-panel-header">
            <div>
              <span className="panel-kicker">COMMUNITY KNOWLEDGE REGISTER</span>
              <h3>Chadereka Ward 1 Flood Sign Indicators</h3>
              <p className="text-muted">
                Established indigenous knowledge indicators used by residents and focal persons to identify impending flash flood events.
              </p>
            </div>
          </div>

          <div className="table-responsive">
            <table className="eoc-table">
              <thead>
                <tr>
                  <th>Code</th>
                  <th>Category</th>
                  <th>{iksLanguage === "sn" ? "Zita reChiratidzo (ChiShona)" : "Flood Sign Indicator (English)"}</th>
                  <th>{iksLanguage === "sn" ? "Tsanangudzo yeMamiriro" : "Environmental Meaning & Threat Level"}</th>
                  <th>{iksLanguage === "sn" ? "Mwaka" : "Season"}</th>
                </tr>
              </thead>
              <tbody>
                {indicators.map((ind) => (
                  <tr key={ind.code}>
                    <td>
                      <code className="code-pill">{ind.code}</code>
                    </td>
                    <td>
                      <span className="category-tag">{ind.category}</span>
                    </td>
                    <td style={{ fontWeight: 600, fontSize: "0.9rem" }}>
                      {iksLanguage === "sn" ? ind.name_sn : ind.name_en}
                    </td>
                    <td>
                      <p style={{ margin: 0, fontSize: "0.85rem", color: "var(--text-muted)" }}>
                        {iksLanguage === "sn" ? ind.meaning_sn : ind.meaning_en}
                      </p>
                    </td>
                    <td className="season-cell">{ind.season || "Rainy Season"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      ) : null}
      {detail || detailLoading || detailError ? (
        <ReportDetailDrawer
          token={token}
          report={detail}
          loading={detailLoading}
          error={detailError}
          onClose={() => {
            setDetail(null);
            setDetailError("");
          }}
          onOpenImage={(src, caption, title) =>
            setLightboxData({ isOpen: true, imageUrl: src, caption, title })
          }
        />
      ) : null}
    </div>
  );
};
