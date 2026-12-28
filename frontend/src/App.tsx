import React, { useEffect, useState } from "react";
import {
  api,
  AssessmentRun,
  AuthUser,
  Conversation,
  FitResponse,
  getStoredToken,
  setStoredToken,
  UserRole,
} from "./api";

type Tab = "overview" | "windowing" | "runs" | "quality" | "traces" | "users";
type AuthMode = "login" | "register";

const ROLE_DESCRIPTIONS: Record<UserRole, string> = {
  admin: "Full control: manage context windows, run tasks, export traces, and manage users & roles.",
  operator: "Operate windows: create conversations, append turns, fit windows, and run assessment tasks.",
  viewer: "Read-only auditor: inspect overview, conversations, quality deltas, and export trace JSON.",
};

export default function App() {
  const [authChecking, setAuthChecking] = useState(true);
  const [currentUser, setCurrentUser] = useState<AuthUser | null>(null);
  const [authMode, setAuthMode] = useState<AuthMode>("login");
  const [authUsername, setAuthUsername] = useState("");
  const [authFullName, setAuthFullName] = useState("");
  const [authPassword, setAuthPassword] = useState("");
  const [authError, setAuthError] = useState<string | null>(null);
  const [authLoading, setAuthLoading] = useState(false);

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
  const [usersList, setUsersList] = useState<AuthUser[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // Forms
  const [newTitle, setNewTitle] = useState("Release Planning Demo");
  const [newCeiling, setNewCeiling] = useState(320);
  const [newReserve, setNewReserve] = useState(80);
  const [newSummaryMax, setNewSummaryMax] = useState(90);
  const [turnRole, setTurnRole] = useState<"user" | "assistant">("user");
  const [turnContent, setTurnContent] = useState("");
  const [useRollingSummary, setUseRollingSummary] = useState(true);

  const canWrite = currentUser?.role === "admin" || currentUser?.role === "operator";
  const isAdmin = currentUser?.role === "admin";
  const selectedConv = conversations.find((c) => c.id === selectedConvId) || null;
  const selectedRun = runs.find((r) => r.id === selectedRunId) || null;

  async function checkBackendReady() {
    try {
      const ready = await api.ready();
      setBackendStatus({ ready: true, tokenizer: ready.tokenizer });
    } catch (e: any) {
      setBackendStatus({ ready: false, tokenizer: "unavailable", error: e.message });
    }
  }

  async function refreshAll(userOverride?: AuthUser | null) {
    const activeUser = userOverride !== undefined ? userOverride : currentUser;
    await checkBackendReady();
    if (!activeUser) return;

    try {
      const [convs, runList] = await Promise.all([api.listConversations(), api.listRuns()]);
      setConversations(convs);
      if (convs.length && !selectedConvId) {
        setSelectedConvId(convs[0].id);
        setNewCeiling(convs[0].context_ceiling);
        setNewReserve(convs[0].completion_reserve);
        setNewSummaryMax(convs[0].summary_max_tokens);
      }
      setRuns(runList);
      if (runList.length && !selectedRunId) setSelectedRunId(runList[0].id);
      if (activeUser.role === "admin") {
        const list = await api.listUsers();
        setUsersList(list);
      }
    } catch (e: any) {
      if (e?.status === 401) {
        setStoredToken(null);
        setCurrentUser(null);
        setAuthError("Your session expired. Please sign in again.");
      } else {
        setError(e.message);
      }
    }
  }

  // Restore session on initial load
  useEffect(() => {
    (async () => {
      await checkBackendReady();
      if (getStoredToken()) {
        try {
          const user = await api.me();
          setCurrentUser(user);
          await refreshAll(user);
        } catch {
          setStoredToken(null);
        }
      }
      setAuthChecking(false);
    })();
  }, []);

  // Poll active assessment runs while queued/running
  useEffect(() => {
    if (!currentUser) return;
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
  }, [runs, currentUser]);

  // Fetch traces when selected run changes
  useEffect(() => {
    if (!currentUser || !selectedRunId) return;
    api
      .getRunTraces(selectedRunId)
      .then((res) => setTraceEvents(res.events))
      .catch(() => setTraceEvents([]));
  }, [selectedRunId, runs, currentUser]);

  function showNotice(message: string) {
    setNotice(message);
    setTimeout(() => setNotice(null), 3500);
  }

  async function handleAuthSubmit(e: React.FormEvent) {
    e.preventDefault();
    setAuthError(null);
    setAuthLoading(true);
    try {
      const res =
        authMode === "login"
          ? await api.login({ username: authUsername.trim(), password: authPassword })
          : await api.register({
              username: authUsername.trim(),
              full_name: authFullName.trim(),
              password: authPassword,
            });
      setStoredToken(res.access_token);
      setCurrentUser(res.user);
      setTab("overview");
      setAuthPassword("");
      setError(null);
      await refreshAll(res.user);
    } catch (err: any) {
      setAuthError(err.message);
    } finally {
      setAuthLoading(false);
    }
  }

  function fillDemo(username: string, password: string) {
    setAuthMode("login");
    setAuthUsername(username);
    setAuthPassword(password);
    setAuthError(null);
  }

  async function handleLogout() {
    try {
      await api.logout();
    } catch {
      // stateless logout; always clear client state
    }
    setStoredToken(null);
    setCurrentUser(null);
    setConversations([]);
    setRuns([]);
    setUsersList([]);
    setFitResult(null);
    setTraceEvents([]);
    setSelectedConvId("");
    setSelectedRunId("");
    setError(null);
    setNotice(null);
  }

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
      showNotice(`Created conversation "${created.title}".`);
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
      showNotice(`Appended ${turnRole} turn.`);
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
      showNotice("Updated conversation token limits.");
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
      showNotice("Backend window fit completed.");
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
      showNotice(`Queued assessment run "${task.toUpperCase()}".`);
    } catch (err: any) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  async function handleExportTrace(runId: string) {
    setError(null);
    try {
      await api.exportTraceFile(runId);
    } catch (err: any) {
      setError(err.message);
    }
  }

  async function handleRoleChange(userId: string, role: UserRole, isActive: boolean) {
    setError(null);
    setLoading(true);
    try {
      await api.updateUserRole(userId, { role, is_active: isActive });
      const list = await api.listUsers();
      setUsersList(list);
      showNotice("Updated user role permissions.");
    } catch (err: any) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  // -------------------------------------------------------------------------
  // Auth Loading / Login & Registration View
  // -------------------------------------------------------------------------
  if (authChecking) {
    return (
      <div className="auth-shell">
        <div className="card">
          <div className="row">
            <div className="brand-icon">CW</div>
            <div>
              <h2>Context Window Manager</h2>
              <div className="muted">Checking active session...</div>
            </div>
          </div>
        </div>
      </div>
    );
  }

  if (!currentUser) {
    return (
      <div className="auth-shell">
        <div className="auth-grid">
          <section className="auth-hero">
            <div>
              <div className="row">
                <div className="brand-icon">CW</div>
                <span className={`badge ${backendStatus.ready ? "ok" : "err"}`}>
                  {backendStatus.ready ? `API Ready · ${backendStatus.tokenizer}` : "API Unavailable"}
                </span>
              </div>
              <h1>Context Window Manager</h1>
              <p className="subtitle" style={{ fontSize: "0.95rem", lineHeight: 1.55 }}>
                Role-based workspace for token accounting, oldest-first sliding eviction, bounded rolling summaries,
                200-turn overflow testing, and recall quality benchmarking.
              </p>

              <div className="role-card-list">
                {(["admin", "operator", "viewer"] as UserRole[]).map((r) => (
                  <div className="role-card" key={r}>
                    <div>
                      <span className={`role-pill ${r}`}>{r}</span>
                      <div className="muted" style={{ marginTop: "0.25rem", fontSize: "0.78rem" }}>
                        {ROLE_DESCRIPTIONS[r]}
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            </div>

            <div className="muted" style={{ marginTop: "1.5rem", fontSize: "0.76rem" }}>
              Self-registration assigns the least-privilege <strong>viewer</strong> role. Passwords are stored using
              salted <code>scrypt</code> hashes and authenticated via HS256 signed tokens.
            </div>
          </section>

          <section className="auth-card">
            <div className="auth-switch" role="tablist" aria-label="Authentication mode">
              <button
                type="button"
                role="tab"
                aria-selected={authMode === "login"}
                className={authMode === "login" ? "active" : ""}
                onClick={() => {
                  setAuthMode("login");
                  setAuthError(null);
                }}
              >
                Sign In
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={authMode === "register"}
                className={authMode === "register" ? "active" : ""}
                onClick={() => {
                  setAuthMode("register");
                  setAuthError(null);
                }}
              >
                Create Viewer Account
              </button>
            </div>

            <h2>{authMode === "login" ? "Welcome back" : "Register read-only account"}</h2>
            <p className="muted" style={{ marginTop: 0 }}>
              {authMode === "login"
                ? "Sign in with your assigned role credentials."
                : "New accounts start as Viewer. An Admin can promote roles later."}
            </p>

            {authError && (
              <div className="banner error" role="alert" style={{ marginTop: "0.75rem" }}>
                {authError}
              </div>
            )}

            <form onSubmit={handleAuthSubmit}>
              <label>
                Username
                <input
                  value={authUsername}
                  onChange={(e) => setAuthUsername(e.target.value)}
                  placeholder="e.g. admin"
                  autoComplete="username"
                  required
                />
              </label>

              {authMode === "register" && (
                <label>
                  Full Name
                  <input
                    value={authFullName}
                    onChange={(e) => setAuthFullName(e.target.value)}
                    placeholder="e.g. Priya Sharma"
                    required
                  />
                </label>
              )}

              <label>
                Password
                <input
                  type="password"
                  value={authPassword}
                  onChange={(e) => setAuthPassword(e.target.value)}
                  placeholder={authMode === "register" ? "Minimum 8 characters" : "Enter password"}
                  autoComplete={authMode === "login" ? "current-password" : "new-password"}
                  required
                />
              </label>

              <button
                className="primary"
                type="submit"
                disabled={authLoading || !backendStatus.ready}
                style={{ width: "100%", marginTop: "1rem", padding: "0.7rem" }}
              >
                {authLoading ? "Please wait..." : authMode === "login" ? "Sign In" : "Create Account"}
              </button>
            </form>

            {authMode === "login" && (
              <div style={{ marginTop: "1.25rem" }}>
                <div className="muted" style={{ fontSize: "0.75rem", textTransform: "uppercase", letterSpacing: "0.04em" }}>
                  Quick Demo Fill
                </div>
                <div className="demo-btns">
                  <button type="button" className="secondary sm" onClick={() => fillDemo("admin", "Admin@1234")}>
                    Admin
                  </button>
                  <button type="button" className="secondary sm" onClick={() => fillDemo("operator", "Operator@1234")}>
                    Operator
                  </button>
                  <button type="button" className="secondary sm" onClick={() => fillDemo("viewer", "Viewer@1234")}>
                    Viewer
                  </button>
                </div>
              </div>
            )}
          </section>
        </div>
      </div>
    );
  }

  // -------------------------------------------------------------------------
  // Main Authenticated Dashboard
  // -------------------------------------------------------------------------
  const latestOverflow = runs.find(
    (r) => r.status === "completed" && (r.task_name === "task4" || r.task_name === "all")
  );
  const overflowData =
    latestOverflow?.task_name === "all" ? latestOverflow.result_json?.task4 : latestOverflow?.result_json;

  const latestQuality = runs.find(
    (r) => r.status === "completed" && (r.task_name === "task5" || r.task_name === "all")
  );
  const qualityData =
    latestQuality?.task_name === "all" ? latestQuality.result_json?.task5 : latestQuality?.result_json;

  const acc = fitResult?.fitted.accounting;
  const pct = (val: number, ceiling: number) => `${Math.max(0, Math.min(100, (val / Math.max(ceiling, 1)) * 100))}%`;

  const visibleTabs: { id: Tab; label: string }[] = [
    { id: "overview", label: "Overview" },
    { id: "windowing", label: "Windowing" },
    { id: "runs", label: "Assessment Runs" },
    { id: "quality", label: "Quality Comparison" },
    { id: "traces", label: "Traces" },
  ];
  if (isAdmin) {
    visibleTabs.push({ id: "users", label: "Users & Roles" });
  }

  return (
    <div className="app">
      <header className="app-header">
        <div className="brand">
          <div className="brand-icon">CW</div>
          <div>
            <h1>Context Window Manager</h1>
            <div className="subtitle">
              Window accounting · Sliding eviction · Rolling summary · 200-turn overflow · Quality delta
            </div>
          </div>
        </div>

        <div className="header-controls">
          <span className={`badge ${backendStatus.ready ? "ok" : "err"}`}>
            {backendStatus.ready ? `Ready · ${backendStatus.tokenizer}` : "Backend Offline"}
          </span>
          <div className="user-chip" title={currentUser.full_name}>
            <span className="avatar">{currentUser.username.slice(0, 2).toUpperCase()}</span>
            <span className="user-chip-name">{currentUser.username}</span>
            <span className={`role-pill ${currentUser.role}`}>{currentUser.role}</span>
          </div>
          <button className="secondary sm" onClick={() => refreshAll()}>Refresh</button>
          <button className="danger sm" onClick={handleLogout}>Sign Out</button>
        </div>
      </header>

      {!backendStatus.ready && (
        <div className="banner error" role="alert">
          Backend API is unreachable ({backendStatus.error || "connection refused"}). Start the backend server or Docker
          Compose stack.
        </div>
      )}

      {error && (
        <div className="banner error" role="alert">
          <span>{error}</span>
          <button className="secondary sm" onClick={() => setError(null)}>Dismiss</button>
        </div>
      )}

      {notice && (
        <div className="banner ok" role="status">
          <span>{notice}</span>
        </div>
      )}

      <nav className="tabs" role="tablist" aria-label="Application sections">
        {visibleTabs.map((t) => (
          <button key={t.id} role="tab" aria-selected={tab === t.id} onClick={() => setTab(t.id)}>
            {t.label}
          </button>
        ))}
      </nav>

      {/* ------------------------- OVERVIEW TAB ------------------------- */}
      {tab === "overview" && (
        <div className="stack">
          <div className="grid">
            <div className="card card-accent">
              <h2>Workspace Access ({currentUser.role.toUpperCase()})</h2>
              <p className="muted" style={{ marginTop: 0 }}>{ROLE_DESCRIPTIONS[currentUser.role]}</p>
              <div className="row" style={{ marginTop: "0.75rem" }}>
                {currentUser.permissions.map((p) => (
                  <code key={p}>{p}</code>
                ))}
              </div>
            </div>

            <div className="card">
              <h2>Quick Assessment Controls</h2>
              <p className="muted" style={{ marginTop: 0 }}>
                {canWrite
                  ? "Launch any Topic 2 benchmark task in deterministic local mode (no external API key required)."
                  : "Read-only viewer role: switch to Operator or Admin to launch new assessment runs."}
              </p>
              <div className="row" style={{ marginTop: "0.85rem" }}>
                <button
                  className="primary"
                  disabled={loading || !backendStatus.ready || !canWrite}
                  onClick={() => handleStartRun("all")}
                >
                  Run All 5 Tasks + Guardrails
                </button>
                <button
                  className="secondary"
                  disabled={loading || !backendStatus.ready || !canWrite}
                  onClick={() => handleStartRun("task4")}
                >
                  Run 200-Turn Overflow
                </button>
                <button
                  className="secondary"
                  disabled={loading || !backendStatus.ready || !canWrite}
                  onClick={() => handleStartRun("task5")}
                >
                  Run Quality Delta
                </button>
              </div>
            </div>
          </div>

          <div className="grid">
            <div className="card">
              <h2>Latest 200-Turn Overflow Summary</h2>
              {overflowData ? (
                <div className="metrics">
                  <div className="metric indigo">
                    <div className="label">Turns</div>
                    <div className="value">{overflowData.total_turns}</div>
                  </div>
                  <div className="metric warn">
                    <div className="label">Evictions</div>
                    <div className="value">{overflowData.total_evictions}</div>
                  </div>
                  <div className="metric">
                    <div className="label">Max Usage</div>
                    <div className="value">
                      {overflowData.max_observed_usage}/{overflowData.context_ceiling}
                    </div>
                  </div>
                  <div className={`metric ${overflowData.overflow_errors === 0 ? "ok" : "err"}`}>
                    <div className="label">Overflow Errors</div>
                    <div className="value">{overflowData.overflow_errors}</div>
                  </div>
                </div>
              ) : (
                <div className="empty-state">
                  No completed overflow run yet. Launch &ldquo;Run 200-Turn Overflow&rdquo; to generate evidence.
                </div>
              )}
            </div>

            <div className="card">
              <h2>Latest Quality Delta Snapshot</h2>
              {qualityData ? (
                <div className="metrics">
                  <div className="metric warn">
                    <div className="label">Truncation Avg</div>
                    <div className="value">{qualityData.truncation_aggregate}</div>
                  </div>
                  <div className="metric ok">
                    <div className="label">Summary Avg</div>
                    <div className="value">{qualityData.summary_aggregate}</div>
                  </div>
                  <div className="metric indigo">
                    <div className="label">Recall Delta</div>
                    <div className="value">
                      {qualityData.aggregate_delta >= 0
                        ? `+${qualityData.aggregate_delta}`
                        : qualityData.aggregate_delta}
                    </div>
                  </div>
                </div>
              ) : (
                <div className="empty-state">
                  No completed Task 5 benchmark yet. Run &ldquo;Quality Delta&rdquo; to compare strategies.
                </div>
              )}
            </div>
          </div>
        </div>
      )}

      {/* ------------------------- WINDOWING TAB ------------------------- */}
      {tab === "windowing" && (
        <div className="grid">
          <div className="card">
            <h2>Conversations &amp; Budget Controls</h2>
            {!canWrite && (
              <div className="banner info" style={{ marginTop: "0.65rem" }}>
                Read-only Viewer mode: you can inspect conversations and fit results, while write controls require
                Operator or Admin.
              </div>
            )}

            <form onSubmit={handleCreateConversation}>
              <label>
                New Conversation Title
                <input
                  value={newTitle}
                  onChange={(e) => setNewTitle(e.target.value)}
                  disabled={!canWrite}
                  required
                />
              </label>
              <div className="row">
                <label style={{ flex: 1, minWidth: 110 }}>
                  Context Ceiling
                  <input
                    type="number"
                    min={64}
                    max={128000}
                    value={newCeiling}
                    disabled={!canWrite}
                    onChange={(e) => setNewCeiling(Number(e.target.value))}
                  />
                </label>
                <label style={{ flex: 1, minWidth: 110 }}>
                  Completion Reserve
                  <input
                    type="number"
                    min={0}
                    max={32000}
                    value={newReserve}
                    disabled={!canWrite}
                    onChange={(e) => setNewReserve(Number(e.target.value))}
                  />
                </label>
                <label style={{ flex: 1, minWidth: 110 }}>
                  Summary Cap
                  <input
                    type="number"
                    min={10}
                    max={4000}
                    value={newSummaryMax}
                    disabled={!canWrite}
                    onChange={(e) => setNewSummaryMax(Number(e.target.value))}
                  />
                </label>
              </div>
              <button className="primary" type="submit" disabled={loading || !canWrite} style={{ marginTop: "0.75rem" }}>
                Create Conversation
              </button>
            </form>

            <hr className="divider" />

            <label>
              Select Conversation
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
                <option value="">-- Select Conversation --</option>
                {conversations.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.title} ({c.turns.length} turns)
                  </option>
                ))}
              </select>
            </label>

            {selectedConv && (
              <form onSubmit={handleAddTurn} style={{ marginTop: "0.85rem" }}>
                <h3>Append Turn</h3>
                <label>
                  Role
                  <select
                    value={turnRole}
                    disabled={!canWrite}
                    onChange={(e) => setTurnRole(e.target.value as "user" | "assistant")}
                  >
                    <option value="user">user</option>
                    <option value="assistant">assistant</option>
                  </select>
                </label>
                <label>
                  Content
                  <textarea
                    rows={3}
                    value={turnContent}
                    disabled={!canWrite}
                    onChange={(e) => setTurnContent(e.target.value)}
                    placeholder="e.g. PROJECT: Orion-7. DEADLINE: 2026-11-30."
                  />
                </label>
                <div className="row" style={{ marginTop: "0.75rem" }}>
                  <button className="primary" type="submit" disabled={loading || !canWrite}>
                    Add Turn
                  </button>
                  <button className="secondary" type="button" disabled={loading || !canWrite} onClick={handleSaveLimits}>
                    Save Limits
                  </button>
                  <button className="secondary" type="button" disabled={loading || !canWrite} onClick={handleFitWindow}>
                    Run Window Fit
                  </button>
                </div>
                <div style={{ marginTop: "0.65rem" }}>
                  <label className="checkbox-label">
                    <input
                      type="checkbox"
                      checked={useRollingSummary}
                      disabled={!canWrite}
                      onChange={(e) => setUseRollingSummary(e.target.checked)}
                    />
                    Fold evicted turns into bounded rolling summary
                  </label>
                </div>
              </form>
            )}
          </div>

          <div className="card">
            <h2>Backend Token Accounting &amp; Eviction View</h2>
            {fitResult && acc ? (
              <>
                <div className="budget-meter">
                  <div className="row space-between">
                    <span className="muted">
                      <strong>{acc.total_reserved_usage}</strong> / {acc.context_ceiling} tokens reserved
                    </span>
                    <span className={`badge ${acc.fits ? "ok" : "err"}`}>{acc.fits ? "FITS" : "OVERFLOW"}</span>
                  </div>
                  <div className="budget-bar" aria-label="Token budget breakdown">
                    <div
                      className="seg-system"
                      style={{ width: pct(acc.system_tokens, acc.context_ceiling) }}
                      title={`System: ${acc.system_tokens}`}
                    />
                    <div
                      className="seg-summary"
                      style={{ width: pct(acc.summary_tokens, acc.context_ceiling) }}
                      title={`Summary: ${acc.summary_tokens}`}
                    />
                    <div
                      className="seg-history"
                      style={{ width: pct(acc.history_tokens, acc.context_ceiling) }}
                      title={`History: ${acc.history_tokens}`}
                    />
                    <div
                      className="seg-reserve"
                      style={{ width: pct(acc.completion_reserve, acc.context_ceiling) }}
                      title={`Reserve: ${acc.completion_reserve}`}
                    />
                  </div>
                  <div className="budget-legend">
                    <span className="legend-item">
                      <span className="dot seg-system" /> System ({acc.system_tokens})
                    </span>
                    <span className="legend-item">
                      <span className="dot seg-summary" /> Summary ({acc.summary_tokens})
                    </span>
                    <span className="legend-item">
                      <span className="dot seg-history" /> History ({acc.history_tokens})
                    </span>
                    <span className="legend-item">
                      <span className="dot seg-reserve" /> Reserve ({acc.completion_reserve})
                    </span>
                    <span className="legend-item">Free ({acc.free_tokens})</span>
                  </div>
                </div>

                <div className="metrics">
                  <div className="metric">
                    <div className="label">Input Tokens</div>
                    <div className="value">{acc.input_tokens}</div>
                  </div>
                  <div className="metric indigo">
                    <div className="label">Total Reserved</div>
                    <div className="value">{acc.total_reserved_usage}</div>
                  </div>
                  <div className={`metric ${acc.free_tokens >= 0 ? "ok" : "err"}`}>
                    <div className="label">Free Tokens</div>
                    <div className="value">{acc.free_tokens}</div>
                  </div>
                </div>

                <h3>Protected System Prompt</h3>
                <div className="msg system">{fitResult.system_prompt}</div>

                <h3>Rolling Memo (Separate System Note)</h3>
                <div className="msg summary">
                  {fitResult.rolling_summary || "(empty — no evicted turns folded yet)"}
                </div>

                <h3>Kept History ({fitResult.fitted.kept_history.length})</h3>
                <div className="msg-list">
                  {fitResult.fitted.kept_history.length === 0 ? (
                    <div className="muted">No history messages kept.</div>
                  ) : (
                    fitResult.fitted.kept_history.map((m, i) => (
                      <div key={i} className="msg">
                        <strong>{m.role}:</strong> {m.content}
                      </div>
                    ))
                  )}
                </div>

                <h3>Evicted History ({fitResult.fitted.evicted_history.length})</h3>
                <div className="msg-list">
                  {fitResult.fitted.evicted_history.length === 0 ? (
                    <div className="muted">No messages evicted.</div>
                  ) : (
                    fitResult.fitted.evicted_history.map((m, i) => (
                      <div key={i} className="msg evicted">
                        <strong>{m.role}:</strong> {m.content}
                      </div>
                    ))
                  )}
                </div>
              </>
            ) : (
              <div className="empty-state">
                Select a conversation and run &ldquo;Run Window Fit&rdquo; to inspect the segmented token meter, kept
                vs. evicted turns, and rolling summary memo.
              </div>
            )}
          </div>
        </div>
      )}

      {/* ------------------------- RUNS TAB ------------------------- */}
      {tab === "runs" && (
        <div className="card">
          <div className="card-header">
            <div>
              <h2>Assessment Task Runner</h2>
              <div className="muted">Execute Tasks 1–5 and guardrails demo in background workers.</div>
            </div>
            {!canWrite && <span className="role-pill viewer">Read-Only</span>}
          </div>

          <div className="row" style={{ marginBottom: "1rem" }}>
            {(["task1", "task2", "task3", "task4", "task5", "guardrails", "all"] as const).map((t) => (
              <button
                key={t}
                className={t === "all" ? "primary" : "secondary"}
                disabled={loading || !backendStatus.ready || !canWrite}
                onClick={() => handleStartRun(t)}
              >
                Run {t.toUpperCase()}
              </button>
            ))}
          </div>

          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Run ID</th>
                  <th>Task</th>
                  <th>Status</th>
                  <th>Tokenizer</th>
                  <th>Created (UTC)</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {runs.length === 0 ? (
                  <tr>
                    <td colSpan={6} className="muted" style={{ textAlign: "center", padding: "1.25rem" }}>
                      No assessment runs yet.
                    </td>
                  </tr>
                ) : (
                  runs.map((r) => (
                    <tr key={r.id}>
                      <td>
                        <code>{r.id.slice(0, 8)}</code>
                      </td>
                      <td>
                        <strong>{r.task_name}</strong>
                      </td>
                      <td>
                        <span
                          className={`badge ${
                            r.status === "completed" ? "ok" : r.status === "failed" ? "err" : "warn"
                          }`}
                        >
                          {r.status}
                        </span>
                        {r.error_message && (
                          <div className="muted" style={{ color: "#fca5a5", marginTop: "0.25rem" }}>
                            {r.error_message}
                          </div>
                        )}
                      </td>
                      <td>{r.tokenizer_name}</td>
                      <td>{new Date(r.created_at).toISOString()}</td>
                      <td>
                        <div className="row">
                          <button
                            className="secondary sm"
                            onClick={() => {
                              setSelectedRunId(r.id);
                              setTab("traces");
                            }}
                          >
                            Inspect Trace
                          </button>
                          <button className="secondary sm" onClick={() => handleExportTrace(r.id)}>
                            Export JSON
                          </button>
                        </div>
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* ------------------------- QUALITY TAB ------------------------- */}
      {tab === "quality" && (
        <div className="card">
          <h2>Task 5 — Quality Delta (Truncation vs. Rolling Summary)</h2>
          {qualityData ? (
            <>
              <div className="banner info" style={{ marginTop: "0.75rem" }}>
                {qualityData.benchmark_label}
              </div>
              <p className="muted">
                <strong>Rubric:</strong> {qualityData.rubric}
              </p>
              <div className="metrics">
                <div className="metric warn">
                  <div className="label">Truncation Avg</div>
                  <div className="value">{qualityData.truncation_aggregate}</div>
                </div>
                <div className="metric ok">
                  <div className="label">Rolling Summary Avg</div>
                  <div className="value">{qualityData.summary_aggregate}</div>
                </div>
                <div className="metric indigo">
                  <div className="label">Aggregate Delta</div>
                  <div className="value">
                    {qualityData.aggregate_delta >= 0
                      ? `+${qualityData.aggregate_delta}`
                      : qualityData.aggregate_delta}
                  </div>
                </div>
              </div>
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Fact</th>
                      <th>Question</th>
                      <th>Expected</th>
                      <th>Truncation</th>
                      <th>Summary</th>
                      <th>Delta</th>
                    </tr>
                  </thead>
                  <tbody>
                    {qualityData.per_question?.map((q: any) => (
                      <tr key={q.fact_key}>
                        <td>
                          <strong>{q.fact_key}</strong>
                        </td>
                        <td>{q.question}</td>
                        <td>
                          <code>{q.expected}</code>
                        </td>
                        <td>
                          {q.truncation_score} <span className="muted">({q.truncation_answer})</span>
                        </td>
                        <td>
                          {q.summary_score} <span className="muted">({q.summary_answer})</span>
                        </td>
                        <td>
                          <span className={`badge ${q.delta > 0 ? "ok" : q.delta < 0 ? "err" : "warn"}`}>
                            {q.delta >= 0 ? `+${q.delta}` : q.delta}
                          </span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </>
          ) : (
            <div className="empty-state" style={{ marginTop: "0.75rem" }}>
              No completed Task 5 run yet. Start Task 5 from the Assessment Runs tab.
            </div>
          )}
        </div>
      )}

      {/* ------------------------- TRACES TAB ------------------------- */}
      {tab === "traces" && (
        <div className="card">
          <div className="card-header">
            <div>
              <h2>Structured Traces</h2>
              <div className="muted">Secret-redacted JSON telemetry emitted during execution.</div>
            </div>
            {selectedRun && (
              <button className="primary" onClick={() => handleExportTrace(selectedRun.id)}>
                Download Trace JSON
              </button>
            )}
          </div>
          <label>
            Select Run
            <select value={selectedRunId} onChange={(e) => setSelectedRunId(e.target.value)}>
              <option value="">-- Select Run --</option>
              {runs.map((r) => (
                <option key={r.id} value={r.id}>
                  {r.task_name} · {r.id.slice(0, 8)} ({r.status})
                </option>
              ))}
            </select>
          </label>
          {traceEvents.length > 100 && (
            <div className="banner info" style={{ marginTop: "0.75rem", marginBottom: 0 }}>
              Showing first 100 of {traceEvents.length} trace events. Use &ldquo;Download Trace JSON&rdquo; for the
              complete trace.
            </div>
          )}
          <div className="table-wrap" style={{ marginTop: "0.85rem" }}>
            <table>
              <thead>
                <tr>
                  <th>UTC Time</th>
                  <th>Operation</th>
                  <th>Attempt</th>
                  <th>Duration (ms)</th>
                  <th>Outcome</th>
                  <th>Failure Category</th>
                </tr>
              </thead>
              <tbody>
                {traceEvents.length === 0 ? (
                  <tr>
                    <td colSpan={6} className="muted" style={{ textAlign: "center", padding: "1.25rem" }}>
                      No trace events for this run.
                    </td>
                  </tr>
                ) : (
                  traceEvents.slice(0, 100).map((ev, idx) => (
                    <tr key={idx}>
                      <td>{ev.timestamp_utc}</td>
                      <td>
                        <code>{ev.operation}</code>
                      </td>
                      <td>{ev.attempt}</td>
                      <td>{ev.duration_ms}</td>
                      <td>
                        <span
                          className={`badge ${ev.outcome === "success" || ev.outcome === "fits" ? "ok" : "warn"}`}
                        >
                          {ev.outcome}
                        </span>
                      </td>
                      <td>{ev.failure_category || "—"}</td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* ------------------------- USERS & ROLES TAB (ADMIN ONLY) ------------------------- */}
      {tab === "users" && isAdmin && (
        <div className="card">
          <div className="card-header">
            <div>
              <h2>Users &amp; Role Management</h2>
              <div className="muted">Admin-only module for promoting/demoting roles and activating accounts.</div>
            </div>
            <span className="role-pill admin">Admin Only</span>
          </div>

          <div className="grid-3" style={{ marginBottom: "1rem" }}>
            {(["admin", "operator", "viewer"] as UserRole[]).map((r) => (
              <div className="metric" key={r}>
                <div className="label">{r} users</div>
                <div className="value">{usersList.filter((u) => u.role === r).length}</div>
              </div>
            ))}
          </div>

          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Username</th>
                  <th>Full Name</th>
                  <th>Role</th>
                  <th>Status</th>
                  <th>Update Role</th>
                  <th>Active</th>
                </tr>
              </thead>
              <tbody>
                {usersList.map((u) => {
                  const isSelf = u.id === currentUser.id;
                  return (
                    <tr key={u.id}>
                      <td>
                        <strong>{u.username}</strong> {isSelf && <span className="muted">(you)</span>}
                      </td>
                      <td>{u.full_name}</td>
                      <td>
                        <span className={`role-pill ${u.role}`}>{u.role}</span>
                      </td>
                      <td>
                        <span className={`badge ${u.is_active ? "ok" : "err"}`}>
                          {u.is_active ? "active" : "disabled"}
                        </span>
                      </td>
                      <td>
                        <select
                          value={u.role}
                          disabled={loading || isSelf}
                          style={{ marginTop: 0, maxWidth: 150 }}
                          onChange={(e) => handleRoleChange(u.id, e.target.value as UserRole, u.is_active)}
                        >
                          <option value="admin">admin</option>
                          <option value="operator">operator</option>
                          <option value="viewer">viewer</option>
                        </select>
                      </td>
                      <td>
                        <button
                          className={u.is_active ? "danger sm" : "secondary sm"}
                          disabled={loading || isSelf}
                          onClick={() => handleRoleChange(u.id, u.role, !u.is_active)}
                        >
                          {u.is_active ? "Disable" : "Enable"}
                        </button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}
