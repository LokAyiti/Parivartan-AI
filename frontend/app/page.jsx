"use client";

import { useEffect, useState } from "react";
import TopBar from "../components/TopBar";
import ResumeForm from "../components/ResumeForm";
import Preview from "../components/Preview";
import AtsGauge from "../components/AtsGauge";
import ChangeReportPanel from "../components/ChangeReportPanel";
import SettingsPanel, { loadLlmSettings } from "../components/SettingsPanel";
import {
  parseResume, startScrape, pollScrape, rewriteResume,
  scoreResume, exportDocx, downloadBlob,
} from "../lib/api";

const EMPTY_RESUME = {
  contact: "", headline: "", summary: "", skills: [],
  experience: [], projects: [], education: [], certifications: [],
  raw_text: "",
};

export default function Page() {
  const [resume, setResume] = useState(EMPTY_RESUME);
  const [profile, setProfile] = useState(null);
  const [report, setReport] = useState(null);
  const [scoreData, setScoreData] = useState(null);
  const [llm, setLlm] = useState(null);
  const [showSettings, setShowSettings] = useState(false);
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState("");

  // JD input state (paste a seed JD; backend scrapes similar ones).
  const [seedJd, setSeedJd] = useState("");
  const [city, setCity] = useState("");
  const [seedTitle, setSeedTitle] = useState("Data Engineer");

  useEffect(() => { setLlm(loadLlmSettings()); }, []);

  async function guard(fn) {
    setBusy(true);
    try { await fn(); } catch (e) {
      setStatus(`Error: ${e.message}`);
    } finally { setBusy(false); }
  }

  const onImport = (file) => guard(async () => {
    setStatus("Parsing resume...");
    setResume(await parseResume(file));
    setStatus("Resume parsed.");
  });

  async function ensureProfile() {
    if (profile) return profile;
    if (!seedJd.trim()) throw new Error("Paste a seed job description first.");
    const { status_url } = await startScrape({
      seedJd, city, seedTitle, postingUrls: [],
    });
    const p = await pollScrape(status_url, (job) =>
      setStatus(`Scraping job postings... ${job.found}/${job.target} found`));
    setProfile(p);
    return p;
  }

  const onTailor = () => guard(async () => {
    const p = await ensureProfile();
    setStatus("Rewriting resume...");
    const { resume: rewritten, change_report } = await rewriteResume({
      resume, targetProfile: p, mode: "strict", city, settings: llm,
    });
    setResume(rewritten);
    setReport(change_report);
    setScoreData(change_report);
    setStatus(`Tailored — ATS ${change_report.ats_score}%`);
  });

  const onScore = () => guard(async () => {
    const p = await ensureProfile();
    setStatus("Scoring...");
    setScoreData(await scoreResume({ resume, targetProfile: p }));
    setStatus("Score updated.");
  });

  const onExport = () => guard(async () => {
    setStatus("Building DOCX...");
    downloadBlob(await exportDocx(resume), "tailored_resume.docx");
    setStatus("DOCX downloaded.");
  });

  return (
    <div className="app-shell">
      <TopBar onImport={onImport} onTailor={onTailor} onScore={onScore}
              onExport={onExport} onSettings={() => setShowSettings(!showSettings)}
              busy={busy} status={status} />

      {showSettings && (
        <div style={{ padding: 12, background: "var(--panel-2)" }}>
          <SettingsPanel initial={llm}
                         onSave={(s) => { setLlm(s); setShowSettings(false); }}
                         onClose={() => setShowSettings(false)} />
        </div>
      )}

      <div style={{ padding: "10px 16px", background: "var(--panel)", borderBottom: "1px solid var(--border)", display: "flex", gap: 10 }}>
        <input style={{ maxWidth: 180 }} placeholder="Target role (e.g. Data Engineer)"
               value={seedTitle} onChange={(e) => setSeedTitle(e.target.value)} />
        <input style={{ maxWidth: 160 }} placeholder="City (e.g. Chicago, IL)"
               value={city} onChange={(e) => setCity(e.target.value)} />
        <textarea rows={1} style={{ flex: 1 }} placeholder="Paste the seed job description here..."
                  value={seedJd} onChange={(e) => setSeedJd(e.target.value)} />
      </div>

      <div className="panels">
        <div className="panel-left">
          <ResumeForm resume={resume} onChange={setResume} />
        </div>
        <div className="panel-right">
          <AtsGauge scoreData={scoreData} />
          <Preview resume={resume} />
          <ChangeReportPanel report={report} />
        </div>
      </div>
    </div>
  );
}
