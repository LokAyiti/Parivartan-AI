// API client for the Parivartan AI backend.
// Base URL comes from NEXT_PUBLIC_API_URL (backend is a separate service).
//
// SECURITY: the user's LLM API key lives ONLY in React state (mirrored to
// sessionStorage, which clears on tab close). It is sent exclusively as the
// X-LLM-API-Key request header to the backend — never to localStorage,
// cookies, or any third party.

const API = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

export const LLM_PROVIDERS = [
  { id: "azure", label: "Azure OpenAI", needsBaseUrl: true },
  { id: "openai", label: "OpenAI", needsBaseUrl: false },
  { id: "anthropic", label: "Anthropic", needsBaseUrl: false },
  { id: "nvidia-nim", label: "NVIDIA NIM", needsBaseUrl: false },
  { id: "gemini", label: "Gemini", needsBaseUrl: false },
  { id: "groq", label: "Groq", needsBaseUrl: false },
];

function llmHeaders(settings) {
  if (!settings?.apiKey) return {};
  const h = {
    "X-LLM-Provider": settings.provider,
    "X-LLM-Model": settings.model,
    "X-LLM-API-Key": settings.apiKey,
  };
  if (settings.baseUrl) h["X-LLM-Base-URL"] = settings.baseUrl;
  return h;
}

async function check(res, label) {
  if (!res.ok) {
    let detail = res.statusText;
    try { detail = (await res.json()).detail || detail; } catch {}
    throw new Error(`${label} failed: ${detail}`);
  }
  return res;
}

export async function parseResume(file) {
  const fd = new FormData();
  fd.append("file", file);
  const res = await fetch(`${API}/parse-resume`, { method: "POST", body: fd });
  return (await check(res, "Parse resume")).json();
}

export async function startScrape({ seedJd, city, seedTitle, postingUrls }) {
  const res = await fetch(`${API}/scrape-jds`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      seed_jd: seedJd, city, seed_title: seedTitle,
      posting_urls: postingUrls || [],
    }),
  });
  return (await check(res, "Start scrape")).json(); // { job_id, status_url }
}

// Poll until the scrape job completes. onProgress({found, target}) drives
// the "Scraping job postings... 4/10 found" indicator.
export async function pollScrape(statusUrl, onProgress, intervalMs = 1500) {
  for (;;) {
    const res = await fetch(`${API}${statusUrl}`);
    const job = await check(res, "Scrape status").then((r) => r.json());
    onProgress?.(job);
    if (job.status === "complete") return job.profile;
    if (job.status === "failed") throw new Error(job.error || "scrape failed");
    await new Promise((r) => setTimeout(r, intervalMs));
  }
}

export async function rewriteResume({ resume, targetProfile, mode, city, settings }) {
  const res = await fetch(`${API}/rewrite`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      ...llmHeaders(settings),
    },
    body: JSON.stringify({
      resume, target_profile: targetProfile, mode, city,
    }),
  });
  return (await check(res, "Rewrite")).json();
}

export async function scoreResume({ resume, targetProfile }) {
  const res = await fetch(`${API}/score`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ resume, target_profile: targetProfile }),
  });
  return (await check(res, "Score")).json();
}

export async function exportDocx(resume) {
  const res = await fetch(`${API}/export`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ resume }),
  });
  await check(res, "Export");
  return res.blob();
}

export function downloadBlob(blob, filename) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}
