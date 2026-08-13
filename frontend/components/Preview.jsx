"use client";

export default function Preview({ resume }) {
  return (
    <div className="preview-doc">
      <h1>{(resume.contact || "Your Name").split("|")[0].trim()}</h1>
      {resume.contact?.includes("|") && (
        <div style={{ color: "#555", fontSize: 12 }}>{resume.contact}</div>
      )}
      {resume.headline && <div className="headline">{resume.headline}</div>}

      {resume.summary && (<><h2>Summary</h2><p>{resume.summary}</p></>)}

      {resume.skills?.length > 0 && (
        <><h2>Skills</h2><p>{resume.skills.join(", ")}</p></>
      )}

      {resume.experience?.length > 0 && (<><h2>Experience</h2>
        {resume.experience.map((e, i) => (
          <div key={i}>
            <strong>{e.title}{e.company ? ` — ${e.company}` : ""}</strong>
            <div style={{ color: "#555", fontSize: 12 }}>{e.dates}</div>
            <ul>{e.bullets.map((b, j) => <li key={j}>{b}</li>)}</ul>
          </div>
        ))}
      </>)}

      {resume.projects?.length > 0 && (<><h2>Projects</h2>
        <ul>{resume.projects.map((p, i) => <li key={i}>{p}</li>)}</ul></>)}

      {resume.education?.length > 0 && (<><h2>Education</h2>
        {resume.education.map((e, i) => <p key={i}>{e}</p>)}</>)}

      {resume.certifications?.length > 0 && (<><h2>Certifications</h2>
        {resume.certifications.map((c, i) => <p key={i}>{c}</p>)}</>)}
    </div>
  );
}
