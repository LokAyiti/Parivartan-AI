"use client";

export default function TopBar({ onImport, onTailor, onScore, onExport, onSettings, busy, status }) {
  return (
    <div className="topbar">
      <span className="brand">Parivartan AI</span>
      <label className="secondary" style={{ padding: "8px 14px", borderRadius: 8, background: "#22304a", fontWeight: 600, cursor: "pointer" }}>
        Import Resume
        <input type="file" accept=".pdf,.docx,.txt" style={{ display: "none" }}
               onChange={(e) => e.target.files[0] && onImport(e.target.files[0])} />
      </label>
      <button onClick={onTailor} disabled={busy}>Tailor to JD</button>
      <button className="secondary" onClick={onScore} disabled={busy}>ATS Score</button>
      <button className="secondary" onClick={onExport}>Download DOCX</button>
      {status && <span className="progress">{status}</span>}
      <span className="spacer" />
      <button className="secondary" onClick={onSettings}>⚙ LLM Settings</button>
    </div>
  );
}
