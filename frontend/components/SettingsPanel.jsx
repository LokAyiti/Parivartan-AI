"use client";

import { useState } from "react";
import { LLM_PROVIDERS } from "../lib/api";

// API key lives ONLY here in React state + sessionStorage (cleared on tab
// close). It is never written to localStorage or cookies.
export function loadLlmSettings() {
  if (typeof window === "undefined") return null;
  const raw = sessionStorage.getItem("parivartan_llm");
  return raw ? JSON.parse(raw) : null;
}

export default function SettingsPanel({ initial, onSave, onClose }) {
  const [provider, setProvider] = useState(initial?.provider || "openai");
  const [model, setModel] = useState(initial?.model || "");
  const [apiKey, setApiKey] = useState(initial?.apiKey || "");
  const [baseUrl, setBaseUrl] = useState(initial?.baseUrl || "");

  const meta = LLM_PROVIDERS.find((p) => p.id === provider);

  function save() {
    const settings = { provider, model, apiKey, baseUrl };
    sessionStorage.setItem("parivartan_llm", JSON.stringify(settings));
    onSave(settings);
  }
  function clear() {
    sessionStorage.removeItem("parivartan_llm");
    setApiKey(""); setModel(""); setBaseUrl("");
    onSave(null);
  }

  return (
    <div className="card">
      <h3>LLM Settings — your key never leaves the browser except as a request header</h3>
      <label>Provider</label>
      <select value={provider} onChange={(e) => setProvider(e.target.value)}>
        {LLM_PROVIDERS.map((p) => (
          <option key={p.id} value={p.id}>{p.label}</option>
        ))}
      </select>
      <label>Model / deployment</label>
      <input value={model} onChange={(e) => setModel(e.target.value)}
             placeholder={provider === "azure" ? "gpt-4o deployment name" : "model name"} />
      {meta?.needsBaseUrl && (
        <>
          <label>Azure endpoint (https://&lt;resource&gt;.openai.azure.com/)</label>
          <input value={baseUrl} onChange={(e) => setBaseUrl(e.target.value)} />
        </>
      )}
      <label>API key (session only — cleared on tab close)</label>
      <input type="password" value={apiKey} onChange={(e) => setApiKey(e.target.value)}
             autoComplete="off" />
      <div className="row" style={{ marginTop: 10 }}>
        <button onClick={save}>Save (session)</button>
        <button className="secondary" onClick={clear}>Clear</button>
        <button className="secondary" onClick={onClose}>Close</button>
      </div>
    </div>
  );
}
