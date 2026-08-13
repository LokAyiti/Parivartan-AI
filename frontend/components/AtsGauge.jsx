"use client";

export default function AtsGauge({ scoreData }) {
  if (!scoreData) {
    return (
      <div className="card">
        <h3>ATS Score</h3>
        <p style={{ color: "var(--muted)" }}>
          Run "ATS Score" after tailoring to see your score and missing keywords.
        </p>
      </div>
    );
  }
  const score = scoreData.ats_score;
  const cls = score >= 90 ? "good" : score >= 60 ? "mid" : "bad";
  return (
    <div className="card">
      <h3>ATS Score</h3>
      <div className="gauge-wrap">
        <span className={`gauge ${cls}`}>{score}%</span>
        <div style={{ flex: 1 }}>
          {Object.entries(scoreData.score_breakdown || {}).map(([k, v]) => (
            <div key={k} style={{ display: "flex", justifyContent: "space-between", fontSize: 12, color: "var(--muted)" }}>
              <span>{k}</span><span>{Math.round(v * 100)}%</span>
            </div>
          ))}
        </div>
      </div>
      {scoreData.keywords_missing?.length > 0 && (
        <>
          <label>Missing keywords</label>
          <div className="kw-chips">
            {scoreData.keywords_missing.map((k) => (
              <span key={k} className="kw missing">{k}</span>
            ))}
          </div>
        </>
      )}
    </div>
  );
}
