import React, { useEffect, useState } from "react";
import { api, AssessmentRun, Conversation, FitResponse } from "./api";

type Tab = "overview" | "windowing" | "runs" | "quality" | "traces";

export default function App() {
  const [tab, setTab] = useState<Tab>("overview");
  const [backendStatus, setBackendStatus] = useState<{ ready: boolean; tokenizer: string; error?: string }>({
    ready: false,
    tokenizer: "unknown",
  });
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [selectedConvId, setSelectedConvId] = useState<string>("");
  const [fitResult, setFitResult] = useState<FitResponse | null>(null);
  const [runs, setRuns] = useState<AssessmentRun[]>([]);
  const [selectedRunId, setSelectedRunId] = useState<string>("");
  const [traceEvents, setTraceEvents] = useState<any[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Forms
  const [newTitle, setNewTitle] = useState("Release Planning Demo");
  const [newCeiling, setNewCeiling] = useState(320);
  const [newReserve, setNewReserve] = useState(80);
  const [newSummaryMax, setNewSummaryMax] = useState(90);
  const [turnRole, setTurnRole] = useState<"user" | "assistant">("user");
  const [turnContent, setTurnContent] = useState("");
  const [useRollingSummary, setUseRollingSummary] = useState(true);

  const selectedConv = conversations.find((c) => c.id === selectedConvId) || null;
  const selectedRun = runs.find((r) => r.id === selectedRunId) || null;

  async function refreshAll() {
    try {
      const ready = await api.ready();
      setBackendStatus({ ready: true, tokenizer: ready.tokenizer });
      const [convs, runList] = await Promise.all([api.listConversations(), api.listRuns()]);
      setConversations(convs);
      if (convs.length && !selectedConvId) setSelectedConvId(convs[0].id);
      setRuns(runList);
      if (runList.length && !selectedRunId) setSelectedRunId(runList[0].id);
    } catch (e: any) {
      setBackendStatus({ ready: false, tokenizer: "unavailable", error: e.message });
    }
  }

  useEffect(() => {
    refreshAll();
  }, []);

  // Poll active runs without blocking browser
  useEffect(() => {
    const hasActive = runs.some((r) => r.status === "queued" || r.status === "running");
    if (!hasActive) return;
    const timer = setInterval(async () => {
      try {
        const updated = await api.listRuns();
        setRuns(updated);
      } catch {
        // ignore transient poll errors
      }
    }, 1000);
    return () => clearInterval(timer);
  }, [runs]);

  useEffect(() => {
    if (!selectedRunId) return;
    api
      .getRunTraces(selectedRunId)
      .then((res) => setTraceEvents(res.events))
      .catch(() => setTraceEvents([]));
  }, [selectedRunId, runs]);

  async function handleCreateConversation(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      const created = await api.createConversation({
        title: newTitle.trim(),
        system_prompt:
          "You are a precise technical assistant. Stay accurate, concise, and faithful to the conversation.",
        context_ceiling: Number(newCeiling),
        completion_reserve: Number(newReserve),
        summary_max_tokens: Number(newSummaryMax),
      });
      await refreshAll();
      setSelectedConvId(created.id);
      setFitResult(null);
    } catch (err: any) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  async function handleAddTurn(e: React.FormEvent) {
    e.preventDefault();
    if (!selectedConvId || !turnContent.trim()) return;
    setError(null);
    setLoading(true);
    try {
      await api.appendTurn(selectedConvId, { role: turnRole, content: turnContent.trim() });
      setTurnContent("");
      await refreshAll();
    } catch (err: any) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  async function handleSaveLimits() {
    if (!selectedConvId) return;
    setError(null);
    setLoading(true);
    try {
      await api.updateLimits(selectedConvId, {
        context_ceiling: Number(newCeiling),
        completion_reserve: Number(newReserve),
        summary_max_tokens: Number(newSummaryMax),
      });
      await refreshAll();
    } catch (err: any) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  async function handleFitWindow() {
    if (!selectedConvId) return;
    setError(null);
    setLoading(true);
    try {
      const res = await api.fitWindow({
        conversation_id: selectedConvId,
        use_rolling_summary: useRollingSummary,
        context_ceiling: Number(newCeiling),
        completion_reserve: Number(newReserve),
        summary_max_tokens: Number(newSummaryMax),
      });
      setFitResult(res);
      await refreshAll();
    } catch (err: any) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  async function handleStartRun(task: "task1" | "task2" | "task3" | "task4" | "task5" | "guardrails" | "all") {
    setError(null);
    setLoading(true);
    try {
      const run = await api.startRun({
        task,
        context_ceiling: Number(newCeiling),
        completion_reserve: Number(newReserve),
        summary_max_tokens: Number(newSummaryMax),
        total_turns: 200,
      });
      await refreshAll();
      setSelectedRunId(run.id);
    } catch (err: any) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  const latestOverflow = runs.find((r) => r.status === "completed" && (r.task_name === "task4" || r.task_name === "all"));
  const overflowData =
    latestOverflow?.task_name === "all" ? latestOverflow.result_json?.task4 : latestOverflow?.result_json;

  const latestQuality = runs.find((r) => r.status === "completed" && (r.task_name === "task5" || r.task_name === "all"));
  const qualityData =
    latestQuality?.task_name === "all" ? latestQuality.result_json?.task5 : latestQuality?.result_json;

  return (
    <div className="app">
      <header>
        <div>
          <h1>Context Window Manager (Topic 2)</h1>
          <div className="muted">Window accounting · Sliding eviction · Rolling summary · 200-turn overflow · Quality delta</div>
        </div>
        <div className="row">
          <span className={`badge ${backendStatus.ready ? "ok" : "err"}`}>
            {backendStatus.ready ? `Backend Ready (${backendStatus.tokenizer})` : "Backend Unavailable"}
          </span>
          <button className="secondary" onClick={refreshAll}>Refresh</button>
        </div>
      </header>

      {!backendStatus.ready && (
        <div className="banner error" role="alert">
          Backend API is unreachable ({backendStatus.error || "connection refused"}). Start the backend server or Docker Compose stack.
        </div>
      )}

      {error && (
        <div className="banner error" role="alert">
          {error}
        </div>
      )}

      <nav className="tabs" role="tablist" aria-label="Application sections">
        {(["overview", "windowing", "runs", "quality", "traces"] as Tab[]).map((t) => (
          <button
            key={t}
            role="tab"
            aria-selected={tab === t}
            onClick={() => setTab(t)}
          >
            {t === "overview" && "Overview"}
            {t === "windowing" && "Windowing"}
            {t === "runs" && "Assessment Runs"}
            {t === "quality" && "Quality Comparison"}
            {t === "traces" && "Traces"}
          </button>
        ))}
      </nav>

      {tab === "overview" && (
        <div className="grid">
          <div className="card">
            <h2>Quick Assessment Controls</h2>
            <p className="muted">Run any Topic 2 assessment task in deterministic local mode (no API key required).</p>
            <div className="row">
              <button className="primary" disabled={loading || !backendStatus.ready} onClick={() => handleStartRun("all")}>
                Run All 5 Tasks + Guardrails
              </button>
              <button className="secondary" disabled={loading || !backendStatus.ready} onClick={() => handleStartRun("task4")}>
                Run 200-Turn Overflow
              </button>
              <button className="secondary" disabled={loading || !backendStatus.ready} onClick={() => handleStartRun("task5")}>
                Run Quality Delta
              </button>
            </div>
          </div>

          <div className="card">
            <h2>Latest 200-Turn Overflow Summary</h2>
            {overflowData ? (
              <div className="metrics">
                <div className="metric"><div className="label">Turns</div><div className="value">{overflowData.total_turns}</div></div>
                <div className="metric"><div className="label">Evictions</div><div className="value">{overflowData.total_evictions}</div></div>
                <div className="metric"><div className="label">Max Usage</div><div className="value">{overflowData.max_observed_usage}/{overflowData.context_ceiling}</div></div>
                <div className="metric"><div className="label">Overflow Errors</div><div className="value">{overflowData.overflow_errors}</div></div>
              </div>
            ) : (
              <p className="muted">No completed overflow run yet. Click "Run 200-Turn Overflow" to generate evidence.</p>
            )}
          </div>
        </div>
      )}

      {tab === "windowing" && (
        <div className="grid">
          <div className="card">
            <h2>Conversations & Budget Controls</h2>
            <form onSubmit={handleCreateConversation}>
              <label>New Conversation Title
                <input value={newTitle} onChange={(e) => setNewTitle(e.target.value)} required />
              </label>
              <div className="row">
                <label style={{ flex: 1 }}>Context Ceiling
                  <input type="number" min={64} max={128000} value={newCeiling} onChange={(e) => setNewCeiling(Number(e.target.value))} />
                </label>
                <label style={{ flex: 1 }}>Completion Reserve
                  <input type="number" min={0} max={32000} value={newReserve} onChange={(e) => setNewReserve(Number(e.target.value))} />
                </label>
                <label style={{ flex: 1 }}>Summary Cap
                  <input type="number" min={10} max={4000} value={newSummaryMax} onChange={(e) => setNewSummaryMax(Number(e.target.value))} />
                </label>
              </div>
              <button className="primary" type="submit" disabled={loading}>Create Conversation</button>
            </form>

            <label style={{ marginTop: "1rem" }}>Select Conversation
              <select
                value={selectedConvId}
                onChange={(e) => {
                  const id = e.target.value;
                  setSelectedConvId(id);
                  setFitResult(null);
                  const conv = conversations.find((c) => c.id === id);
                  if (conv) {
                    setNewCeiling(conv.context_ceiling);
                    setNewReserve(conv.completion_reserve);
                    setNewSummaryMax(conv.summary_max_tokens);
                  }
                }}
              >
                <option value="">-- Select --</option>
                {conversations.map((c) => (
                  <option key={c.id} value={c.id}>{c.title} ({c.turns.length} turns)</option>
                ))}
              </select>
            </label>

            {selectedConv && (
              <form onSubmit={handleAddTurn} style={{ marginTop: "1rem" }}>
                <h3>Append Turn</h3>
                <label>Role
                  <select value={turnRole} onChange={(e) => setTurnRole(e.target.value as "user" | "assistant")}>
                    <option value="user">user</option>
                    <option value="assistant">assistant</option>
                  </select>
                </label>
                <label>Content
                  <textarea rows={3} value={turnContent} onChange={(e) => setTurnContent(e.target.value)} placeholder="e.g. PROJECT: Orion-7. DEADLINE: 2026-11-30." />
                </label>
                <div className="row">
                  <button className="primary" type="submit" disabled={loading}>Add Turn</button>
                  <button className="secondary" type="button" disabled={loading} onClick={handleSaveLimits}>
                    Save Limits
                  </button>
                  <button className="secondary" type="button" disabled={loading} onClick={handleFitWindow}>
                    Run Backend Window Fit
                  </button>
                  <label style={{ display: "inline-flex", alignItems: "center", gap: "0.4rem", margin: 0 }}>
                    <input type="checkbox" style={{ width: "auto" }} checked={useRollingSummary} onChange={(e) => setUseRollingSummary(e.target.checked)} />
                    Rolling Summary
                  </label>
                </div>
              </form>
            )}
          </div>

          <div className="card">
            <h2>Backend Token Accounting & Eviction View</h2>
            {fitResult ? (
              <>
                <div className="metrics">
                  <div className="metric"><div className="label">Ceiling</div><div className="value">{fitResult.fitted.accounting.context_ceiling}</div></div>
                  <div className="metric"><div className="label">Reserve</div><div className="value">{fitResult.fitted.accounting.completion_reserve}</div></div>
                  <div className="metric"><div className="label">Input Tokens</div><div className="value">{fitResult.fitted.accounting.input_tokens}</div></div>
                  <div className="metric"><div className="label">Total Reserved</div><div className="value">{fitResult.fitted.accounting.total_reserved_usage}</div></div>
                  <div className="metric"><div className="label">Free Tokens</div><div className="value">{fitResult.fitted.accounting.free_tokens}</div></div>
                  <div className="metric">
                    <div className="label">Fit Status</div>
                    <div className="value">
                      <span className={`badge ${fitResult.fitted.accounting.fits ? "ok" : "err"}`}>
                        {fitResult.fitted.accounting.fits ? "FITS" : "OVERFLOW"}
                      </span>
                    </div>
                  </div>
                </div>

                <h3>Protected System Prompt</h3>
                <div className="msg system">{fitResult.system_prompt}</div>

                <h3>Rolling Memo (Separate System Note)</h3>
                <div className="msg">{fitResult.rolling_summary || "(empty — no evicted turns folded yet)"}</div>

                <h3>Kept History ({fitResult.fitted.kept_history.length})</h3>
                <div className="msg-list">
                  {fitResult.fitted.kept_history.map((m, i) => (
                    <div key={i} className="msg"><strong>{m.role}:</strong> {m.content}</div>
                  ))}
                </div>

                <h3>Evicted History ({fitResult.fitted.evicted_history.length})</h3>
                <div className="msg-list">
                  {fitResult.fitted.evicted_history.length === 0 ? (
                    <div className="muted">No messages evicted.</div>
                  ) : (
                    fitResult.fitted.evicted_history.map((m, i) => (
                      <div key={i} className="msg evicted"><strong>{m.role}:</strong> {m.content}</div>
                    ))
                  )}
                </div>
              </>
            ) : (
              <p className="muted">Select a conversation and click "Run Backend Window Fit" to inspect accounting, kept/evicted messages, and rolling memo.</p>
            )}
          </div>
        </div>
      )}

      {tab === "runs" && (
        <div className="card">
          <h2>Assessment Task Runner</h2>
          <div className="row" style={{ marginBottom: "1rem" }}>
            {(["task1", "task2", "task3", "task4", "task5", "guardrails", "all"] as const).map((t) => (
              <button key={t} className={t === "all" ? "primary" : "secondary"} disabled={loading || !backendStatus.ready} onClick={() => handleStartRun(t)}>
                Run {t.toUpperCase()}
              </button>
            ))}
          </div>

          <div className="table-wrap">
            <table>
              <thead>
                <tr><th>Run ID</th><th>Task</th><th>Status</th><th>Tokenizer</th><th>Created (UTC)</th><th>Actions</th></tr>
              </thead>
              <tbody>
                {runs.length === 0 ? (
                  <tr><td colSpan={6} className="muted">No assessment runs yet.</td></tr>
                ) : (
                  runs.map((r) => (
                    <tr key={r.id}>
                      <td><code>{r.id.slice(0, 8)}</code></td>
                      <td>{r.task_name}</td>
                      <td>
                        <span className={`badge ${r.status === "completed" ? "ok" : r.status === "failed" ? "err" : "warn"}`}>{r.status}</span>
                        {r.error_message && <div className="muted" style={{ color: "#fca5a5", marginTop: "0.2rem" }}>{r.error_message}</div>}
                      </td>
                      <td>{r.tokenizer_name}</td>
                      <td>{new Date(r.created_at).toISOString()}</td>
                      <td className="row">
                        <button className="secondary" onClick={() => { setSelectedRunId(r.id); setTab("traces"); }}>Inspect Trace</button>
                        <a className="secondary" href={api.exportTraceUrl(r.id)} download style={{ textDecoration: "none", padding: "0.45rem 0.8rem" }}>Export JSON</a>
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {tab === "quality" && (
        <div className="card">
          <h2>Task 5 — Quality Delta (Truncation vs Rolling Summary)</h2>
          {qualityData ? (
            <>
              <div className="banner info">{qualityData.benchmark_label}</div>
              <p className="muted"><strong>Rubric:</strong> {qualityData.rubric}</p>
              <div className="metrics">
                <div className="metric"><div className="label">Truncation Avg</div><div className="value">{qualityData.truncation_aggregate}</div></div>
                <div className="metric"><div className="label">Rolling Summary Avg</div><div className="value">{qualityData.summary_aggregate}</div></div>
                <div className="metric"><div className="label">Aggregate Delta</div><div className="value">{qualityData.aggregate_delta >= 0 ? `+${qualityData.aggregate_delta}` : qualityData.aggregate_delta}</div></div>
              </div>
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr><th>Fact</th><th>Question</th><th>Expected</th><th>Truncation</th><th>Summary</th><th>Delta</th></tr>
                  </thead>
                  <tbody>
                    {qualityData.per_question?.map((q: any) => (
                      <tr key={q.fact_key}>
                        <td><strong>{q.fact_key}</strong></td>
                        <td>{q.question}</td>
                        <td><code>{q.expected}</code></td>
                        <td>{q.truncation_score} ({q.truncation_answer})</td>
                        <td>{q.summary_score} ({q.summary_answer})</td>
                        <td><strong>{q.delta >= 0 ? `+${q.delta}` : q.delta}</strong></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </>
          ) : (
            <p className="muted">No completed Task 5 run yet. Start Task 5 from the Assessment Runs tab.</p>
          )}
        </div>
      )}

      {tab === "traces" && (
        <div className="card">
          <div className="row" style={{ justifyContent: "space-between", marginBottom: "0.75rem" }}>
            <h2>Structured Traces</h2>
            {selectedRun && (
              <a className="primary" href={api.exportTraceUrl(selectedRun.id)} download style={{ textDecoration: "none" }}>
                Download Trace JSON
              </a>
            )}
          </div>
          <label>Select Run
            <select value={selectedRunId} onChange={(e) => setSelectedRunId(e.target.value)}>
              <option value="">-- Select Run --</option>
              {runs.map((r) => (
                <option key={r.id} value={r.id}>{r.task_name} · {r.id.slice(0, 8)} ({r.status})</option>
              ))}
            </select>
          </label>
          {traceEvents.length > 100 && (
            <div className="banner info" style={{ marginTop: "0.75rem", marginBottom: 0 }}>
              Showing first 100 of {traceEvents.length} trace events. Use "Download Trace JSON" for the complete trace.
            </div>
          )}
          <div className="table-wrap" style={{ marginTop: "0.75rem" }}>
            <table>
              <thead>
                <tr><th>UTC Time</th><th>Operation</th><th>Attempt</th><th>Duration (ms)</th><th>Outcome</th><th>Failure Category</th></tr>
              </thead>
              <tbody>
                {traceEvents.length === 0 ? (
                  <tr><td colSpan={6} className="muted">No trace events for this run.</td></tr>
                ) : (
                  traceEvents.slice(0, 100).map((ev, idx) => (
                    <tr key={idx}>
                      <td>{ev.timestamp_utc}</td>
                      <td><code>{ev.operation}</code></td>
                      <td>{ev.attempt}</td>
                      <td>{ev.duration_ms}</td>
                      <td><span className={`badge ${ev.outcome === "success" || ev.outcome === "fits" ? "ok" : "warn"}`}>{ev.outcome}</span></td>
                      <td>{ev.failure_category || "—"}</td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}
