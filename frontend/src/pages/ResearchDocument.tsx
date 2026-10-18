const DOCUMENT_URL = "/documents/muzaguard-research.pdf";

export default function ResearchDocument() {
  return (
    <div className="reader">
      <header className="reader-header">
        <div className="reader-identity">
          <p className="reader-institution">
            Bindura University of Science Education
          </p>
          <h1>Muzaguard</h1>
          <p className="reader-title">
            An IoT and Explainable ML Flood Early Warning System Integrating
            Indigenous Knowledge Systems (IKS) Reporting and Alerting
          </p>
          <p className="reader-meta">
            Malvin T. Machingura · B226941A · A case of Chadereka Ward 1,
            Muzarabani
          </p>
        </div>
        <div className="reader-actions">
          <a href={DOCUMENT_URL} download="muzaguard-research.pdf">
            Download PDF
          </a>
          <a href={DOCUMENT_URL} target="_blank" rel="noreferrer">
            Open PDF
          </a>
        </div>
      </header>
      <iframe
        className="reader-frame"
        title="Muzaguard research document"
        src={DOCUMENT_URL}
      />
    </div>
  );
}
