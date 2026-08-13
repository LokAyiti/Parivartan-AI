"use client";

// Editable resume form matching the backend Resume dataclass schema:
// contact, headline, summary, skills[], experience[{title,company,dates,bullets[]}],
// projects[], education[], certifications[].
export default function ResumeForm({ resume, onChange }) {
  const set = (patch) => onChange({ ...resume, ...patch });

  const setEntry = (i, patch) => {
    const experience = resume.experience.map((e, j) => (j === i ? { ...e, ...patch } : e));
    set({ experience });
  };
  const setBullet = (ei, bi, value) => {
    const entry = resume.experience[ei];
    setEntry(ei, { bullets: entry.bullets.map((b, j) => (j === bi ? value : b)) });
  };
  const listEditor = (key, label) => (
    <div className="card">
      <h3>{label}</h3>
      {(resume[key] || []).map((item, i) => (
        <div className="bullet-row row" key={i}>
          <input value={item} onChange={(e) =>
            set({ [key]: resume[key].map((x, j) => (j === i ? e.target.value : x)) })} />
          <button className="icon-btn" onClick={() =>
            set({ [key]: resume[key].filter((_, j) => j !== i) })}>✕</button>
        </div>
      ))}
      <button className="add-btn" onClick={() => set({ [key]: [...(resume[key] || []), ""] })}>
        + Add
      </button>
    </div>
  );

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
      <div className="card">
        <h3>Contact Info</h3>
        <label>Contact line</label>
        <input value={resume.contact || ""} onChange={(e) => set({ contact: e.target.value })} />
        <label>Headline / target title</label>
        <input value={resume.headline || ""} onChange={(e) => set({ headline: e.target.value })} />
      </div>

      <div className="card">
        <h3>Summary</h3>
        <textarea rows={4} value={resume.summary || ""}
                  onChange={(e) => set({ summary: e.target.value })} />
      </div>

      <div className="card">
        <h3>Skills</h3>
        <textarea rows={3} value={(resume.skills || []).join(", ")}
                  onChange={(e) => set({ skills: e.target.value.split(",").map((s) => s.trim()).filter(Boolean) })} />
      </div>

      <div className="card">
        <h3>Experience</h3>
        {resume.experience.map((entry, ei) => (
          <div className="entry-card" key={ei}>
            <div className="row">
              <input value={entry.title} placeholder="Title"
                     onChange={(e) => setEntry(ei, { title: e.target.value })} />
              <input value={entry.company} placeholder="Company"
                     onChange={(e) => setEntry(ei, { company: e.target.value })} />
              <input value={entry.dates} placeholder="Dates"
                     onChange={(e) => setEntry(ei, { dates: e.target.value })} />
            </div>
            {entry.bullets.map((b, bi) => (
              <div className="bullet-row row" key={bi} style={{ marginTop: 6 }}>
                <textarea rows={2} value={b} onChange={(e) => setBullet(ei, bi, e.target.value)} />
                <button className="icon-btn" onClick={() =>
                  setEntry(ei, { bullets: entry.bullets.filter((_, j) => j !== bi) })}>✕</button>
              </div>
            ))}
            <button className="add-btn" onClick={() =>
              setEntry(ei, { bullets: [...entry.bullets, ""] })}>+ Bullet</button>
          </div>
        ))}
        <button className="add-btn" onClick={() =>
          set({ experience: [...resume.experience, { title: "", company: "", dates: "", bullets: [] }] })}>
          + Add role
        </button>
      </div>

      {listEditor("projects", "Projects")}
      {listEditor("education", "Education")}
      {listEditor("certifications", "Certifications")}
    </div>
  );
}
