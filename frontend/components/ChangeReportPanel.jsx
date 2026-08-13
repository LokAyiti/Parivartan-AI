"use client";

import { useState } from "react";

export default function ChangeReportPanel({ report }) {
  const [open, setOpen] = useState(false);
  if (!report) return null;
  const reviewCount = report.changes.filter((c) => c.needs_review).length;

  return (
    <div className="card">
      <div className="collapsible-header" onClick={() => setOpen(!open)}>
        <h3 style={{ margin: 0 }}>
          Change Report — {report.changes.length} changes
          {reviewCount > 0 && <span className="needs-review"> · {reviewCount} need review</span>}
        </h3>
        <span>{open ? "▲" : "▼"}</span>
      </div>
      {open && report.changes.map((c, i) => (
        <div className="change-item" key={i}>
          <span className="kind">[{c.kind}] {c.section}</span>{" "}
          {c.needs_review && <span className="needs-review">⚠ NEEDS REVIEW</span>}
          {c.before && <div className="diff-before">− {c.before}</div>}
          <div className="diff-after">+ {c.after}</div>
          <div className="diff-reason">{c.reason}</div>
          {c.traceable_source && c.traceable_source !== c.before && (
            <div className="diff-reason">traceable to: {c.traceable_source}</div>
          )}
        </div>
      ))}
    </div>
  );
}
