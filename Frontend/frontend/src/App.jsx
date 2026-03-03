import { useMemo, useState } from "react";
import "./App.css";

const API_BASE = "http://127.0.0.1:8000";

function safeJobsFromResponse(data) {
  if (Array.isArray(data)) return data;
  if (data && Array.isArray(data.jobs)) return data.jobs;
  if (data && Array.isArray(data.results)) return data.results;
  if (data && Array.isArray(data.data)) return data.data;
  return [];
}

function cleanControlChars(s) {
  if (!s) return "";
  // keep \n \r \t, remove other ASCII control chars
  return String(s).replace(/[\u0000-\u0008\u000B\u000C\u000E-\u001F\u007F]/g, " ");
}

async function tailorForJob(job) {
  const payload = {
    job_title: cleanControlChars(job?.title || ""),
    job_description: cleanControlChars(job?.description || ""),
  };

  const res = await fetch(`${API_BASE}/cv/tailor_for_job`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });

  if (!res.ok) {
    const txt = await res.text().catch(() => "");
    throw new Error(`tailor failed (${res.status}) ${txt}`);
  }

  return res.json();
}

function cut(text, n = 240) {
  if (!text) return "";
  const t = String(text);
  return t.length > n ? t.slice(0, n) + "..." : t;
}

function UploadIcon() {
  return (
    <svg width="34" height="34" viewBox="0 0 24 24" fill="none" aria-hidden="true">
      <path d="M12 3v10" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" />
      <path
        d="M8.5 6.8 12 3.3l3.5 3.5"
        stroke="currentColor"
        strokeWidth="1.6"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
      <path
        d="M5 14.5v3.2A2.3 2.3 0 0 0 7.3 20h9.4A2.3 2.3 0 0 0 19 17.7v-3.2"
        stroke="currentColor"
        strokeWidth="1.6"
        strokeLinecap="round"
      />
    </svg>
  );
}

function App() {
  // CV Analyzer
  const [cvFile, setCvFile] = useState(null);
  const [isDragging, setIsDragging] = useState(false);
  const [topK, setTopK] = useState(10);
  const [isRunning, setIsRunning] = useState(false);

  const [results, setResults] = useState([]);
  const [error, setError] = useState("");

  // Resume Tailor (standalone)
  const [tailorFile, setTailorFile] = useState(null);
  const [jobTitle, setJobTitle] = useState("");
  const [jobDesc, setJobDesc] = useState("");
  const [isTailoring, setIsTailoring] = useState(false);

  // Modal
  const [modalOpen, setModalOpen] = useState(false);
  const [modalJob, setModalJob] = useState(null);
  const [tailorOut, setTailorOut] = useState(null);

  const topKValue = useMemo(() => {
    const v = Number(topK);
    if (!Number.isFinite(v) || v <= 0) return 10;
    if (v > 30) return 30;
    return v;
  }, [topK]);

  const handleDragOver = (e) => {
    e.preventDefault();
    e.stopPropagation();
    setIsDragging(true);
  };

  const handleDragLeave = (e) => {
    e.preventDefault();
    e.stopPropagation();
    setIsDragging(false);
  };

  const handleDrop = (e) => {
    e.preventDefault();
    e.stopPropagation();
    setIsDragging(false);
    const f = e.dataTransfer.files?.[0];
    if (f) setCvFile(f);
  };

  async function uploadCV(file) {
    const fd = new FormData();
    fd.append("file", file);

    const res = await fetch(`${API_BASE}/cv`, {
      method: "POST",
      body: fd,
    });

    if (!res.ok) {
      const txt = await res.text().catch(() => "");
      throw new Error(`upload failed (${res.status}) ${txt}`);
    }
    return res.json();
  }

  async function parseLatestCV() {
    const res = await fetch(`${API_BASE}/cv/parse`, { method: "POST" });
    if (!res.ok) {
      const txt = await res.text().catch(() => "");
      throw new Error(`parse failed (${res.status}) ${txt}`);
    }
    return res.json();
  }

  async function searchJobs(top_k) {
    const res = await fetch(`${API_BASE}/cv/search_jobs?top_k=${top_k}`, { method: "POST" });
    if (!res.ok) {
      const txt = await res.text().catch(() => "");
      throw new Error(`search failed (${res.status}) ${txt}`);
    }
    return res.json();
  }

  function closeModal() {
    setModalOpen(false);
    setModalJob(null);
    setTailorOut(null);
  }

  const runFullFlow = async () => {
    setError("");
    setResults([]);

    setIsRunning(true);
    try {
      if (cvFile) {
        await uploadCV(cvFile);
      }
      await parseLatestCV();

      const data = await searchJobs(topKValue);
      const jobs = safeJobsFromResponse(data);

      setResults(jobs);

      // keep the page usable after search
      window.scrollTo({ top: 0, behavior: "smooth" });
    } catch (e) {
      setError(e?.message || "unknown error");
    } finally {
      setIsRunning(false);
    }
  };

  const searchAgain = async () => {
    setError("");
    setResults([]);

    setIsRunning(true);
    try {
      const data = await searchJobs(topKValue);
      const jobs = safeJobsFromResponse(data);
      setResults(jobs);
      window.scrollTo({ top: 0, behavior: "smooth" });
    } catch (e) {
      setError(e?.message || "unknown error");
    } finally {
      setIsRunning(false);
    }
  };

  const runTailorStandalone = async () => {
    setError("");

    if (!jobTitle.trim()) {
      setError("Missing job title.");
      return;
    }
    if (!jobDesc.trim()) {
      setError("Missing job description.");
      return;
    }

    setIsTailoring(true);
    try {
      // If a CV file is provided here, upload+parse it. Otherwise use last parsed CV.
      if (tailorFile) {
        await uploadCV(tailorFile);
        await parseLatestCV();
      }

      const fakeJob = { title: jobTitle.trim(), description: jobDesc.trim() };

      setModalJob(fakeJob);
      setModalOpen(true);
      setTailorOut(null);

      const out = await tailorForJob(fakeJob);
      setTailorOut(out);
    } catch (e) {
      setError(e?.message || "unknown error");
      closeModal();
    } finally {
      setIsTailoring(false);
    }
  };

  const openTailorForRow = async (job) => {
    setError("");

    setModalJob(job);
    setModalOpen(true);
    setTailorOut(null);

    setIsTailoring(true);
    try {
      const out = await tailorForJob(job);
      setTailorOut(out);
    } catch (e) {
      setError(e?.message || "unknown error");
      closeModal();
    } finally {
      setIsTailoring(false);
    }
  };

  const tailoredSummary = tailorOut?.tailored_summary || "";
  const bullets = Array.isArray(tailorOut?.improvement_bullets) ? tailorOut.improvement_bullets : [];
  const keywords = Array.isArray(tailorOut?.keywords) ? tailorOut.keywords : [];
  const gaps = Array.isArray(tailorOut?.gaps) ? tailorOut.gaps : [];

  return (
    <div className="page">
      <div className="topHeader">
        <h1>AI-Powered Career Assistant</h1>
      </div>

      <div className="cardsGrid">
        {/* CV Analyzer */}
        <div className="card">
          <div className="cardHead">
            <div className="cardTitle">CV Analyzer</div>
          </div>

          <div
            className={`dropzone ${isDragging ? "dropzoneActive" : ""}`}
            onDragOver={handleDragOver}
            onDragLeave={handleDragLeave}
            onDrop={handleDrop}
            onClick={() => document.getElementById("cvInput").click()}
          >
            <div className="dzIcon">
              <UploadIcon />
            </div>
            <div className="dzText">
              <span className="dzLink">Upload your CV</span> or drag and drop
            </div>
            <div className="dzSub">{cvFile ? `Selected: ${cvFile.name}` : "PDF / DOCX supported"}</div>
          </div>

          <input
            id="cvInput"
            type="file"
            style={{ display: "none" }}
            accept=".pdf,.doc,.docx"
            onChange={(e) => setCvFile(e.target.files?.[0] || null)}
          />

          <div className="inlineRow">
            <div className="topk">
              <div className="topkLabel">Top K</div>
              <input
                className="topkInput"
                type="number"
                value={topK}
                onChange={(e) => setTopK(e.target.value)}
                min={1}
                max={30}
              />
            </div>

            <button className="btnPrimary" onClick={runFullFlow} disabled={isRunning}>
              {isRunning ? "Running..." : "Analyze CV & Find Jobs"}
            </button>

            <button className="btnGhost" onClick={searchAgain} disabled={isRunning}>
              Search again
            </button>
          </div>

          {error ? <div className="loading">Error: {error}</div> : null}
        </div>

        {/* Resume Tailor */}
        <div className="card">
          <div className="cardHead">
            <div className="cardTitle">Resume Tailor</div>
          </div>

          <div
            className="dropzone small"
            onClick={() => document.getElementById("tailorInput").click()}
          >
            <div className="dzIcon">
              <UploadIcon />
            </div>
            <div className="dzText">
              <span className="dzLink">Upload resume</span>
            </div>
            <div className="dzSub">{tailorFile ? `Selected: ${tailorFile.name}` : "If empty → uses last uploaded CV"}</div>
          </div>

          <input
            id="tailorInput"
            type="file"
            style={{ display: "none" }}
            accept=".pdf,.doc,.docx"
            onChange={(e) => setTailorFile(e.target.files?.[0] || null)}
          />

          <div className="label">Job Title</div>
          <input
            className="input"
            value={jobTitle}
            onChange={(e) => setJobTitle(e.target.value)}
            placeholder="e.g., Junior Data Analyst"
          />

          <div className="label">Job Description</div>
          <textarea
            className="textarea"
            rows={7}
            value={jobDesc}
            onChange={(e) => setJobDesc(e.target.value)}
            placeholder="Paste the full job description here..."
          />

          <button className="btnPrimary full" onClick={runTailorStandalone} disabled={isTailoring}>
            {isTailoring ? "Tailoring..." : "Tailor Resume"}
          </button>
        </div>
      </div>

      {/* Results */}
      <div className="results">
        <div className="resultsTitle">Results</div>

        <table className="table">
          <thead>
            <tr>
              <th>Role</th>
              <th>Company</th>
              <th>Description</th>
              <th>Link to apply</th>
              <th>AI to tailor</th>
            </tr>
          </thead>

          <tbody>
            {Array.isArray(results) && results.length > 0 ? (
              results.map((job, idx) => (
                <tr key={job.link || `${job.title}-${idx}`}>
                  <td>{job.title || ""}</td>
                  <td>{job.company || ""}</td>
                  <td className="desc">{cut(job.description, 260)}</td>
                  <td>
                    {job.link ? (
                      <a href={job.link} target="_blank" rel="noreferrer">
                        Apply
                      </a>
                    ) : (
                      "-"
                    )}
                  </td>
                  <td>
                    <button className="btnMini" onClick={() => openTailorForRow(job)}>
                      Tailor
                    </button>
                  </td>
                </tr>
              ))
            ) : (
              <tr>
                <td className="empty" colSpan={5}>
                  No results yet
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>

      {/* Modal */}
      {modalOpen ? (
        <div className="overlay" onMouseDown={closeModal}>
          <div className="modal" onMouseDown={(e) => e.stopPropagation()}>
            <div className="modalTop">
              <div>
                <div className="modalTitle">Tailor Output</div>
                <div className="modalSub">
                  {modalJob?.title ? `Job: ${modalJob.title}` : "Job: -"}
                </div>
              </div>
              <button className="btnGhost" onClick={closeModal}>
                Close
              </button>
            </div>

            {!tailorOut ? (
              <div className="loading">{isTailoring ? "Loading..." : "No data"}</div>
            ) : (
              <>
                <div className="block">
                  <div className="blockTitle">Tailored summary</div>
                  <div className="blockText">{tailoredSummary || "-"}</div>
                </div>

                <div className="block">
                  <div className="blockTitle">Improvement bullets</div>
                  <ul className="list">
                    {bullets.length ? bullets.map((b, i) => <li key={i}>{b}</li>) : <li>-</li>}
                  </ul>
                </div>

                <div className="block">
                  <div className="blockTitle">Keywords</div>
                  <div className="blockText">{keywords.length ? keywords.join(", ") : "-"}</div>
                </div>

                <div className="block">
                  <div className="blockTitle">Gaps</div>
                  <ul className="list">
                    {gaps.length ? gaps.map((g, i) => <li key={i}>{g}</li>) : <li>-</li>}
                  </ul>
                </div>
              </>
            )}
          </div>
        </div>
      ) : null}
    </div>
  );
}

export default App;