import { useCallback, useEffect, useRef, useState } from "react";
import { onAuthStateChanged, type User } from "firebase/auth";
import {
  CalendarDays,
  CheckSquare,
  Clock,
  Cloud,
  Download,
  FileInput,
  History,
  Layers,
  LogOut,
  Play,
  Square,
} from "lucide-react";
import { ConstraintAudit } from "./components/ConstraintAudit";
import { HistoryPanel } from "./components/HistoryPanel";
import { IngestionPanel } from "./components/IngestionPanel";
import { TimeBreaksPanel } from "./components/TimeBreaksPanel";
import { TimetableGrid } from "./components/TimetableGrid";
import { WorkloadInspector } from "./components/WorkloadInspector";
import { auth, signInWithGoogleAccount, signOutAccount } from "./lib/firebase";
import {
  buildSnapshotFromRun,
  deleteHistoryItem,
  loadCloudHistory,
  loadLocalHistory,
  renameHistoryItem,
  saveSnapshot,
  type TimetableHistoryItem,
} from "./lib/historyStore";
import type {
  FeasibilityReport,
  HardConstraintDefinition,
  ScheduleConfig,
  TimetableProblem,
  TimetableResult,
} from "./types/timetable";

type NavTab = "schedule" | "timing" | "ingestion" | "workloads" | "history" | "constraints";

function formatUiError(err: unknown): string {
  const msg = err instanceof Error ? err.message : String(err);
  const trimmed = msg.trim();
  if (trimmed.startsWith("{")) {
    try {
      const parsed = JSON.parse(trimmed) as { error?: string; operationType?: string };
      if (parsed?.error) {
        return parsed.operationType ? `${parsed.operationType}: ${parsed.error}` : parsed.error;
      }
    } catch {
      // Fallback to original message
    }
  }
  return msg;
}

export default function App() {
  const [activeTab, setActiveTab] = useState<NavTab>("schedule");
  const [problem, setProblem] = useState<TimetableProblem | null>(null);
  const [sampleSql, setSampleSql] = useState<string>("");
  const [constraints, setConstraints] = useState<HardConstraintDefinition[]>([]);
  const [selectedDivisions, setSelectedDivisions] = useState<string[]>([]);
  const [feasibility, setFeasibility] = useState<FeasibilityReport | null>(null);
  const [result, setResult] = useState<TimetableResult | null>(null);
  const [activeJobId, setActiveJobId] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState<boolean>(true);
  const [isSolving, setIsSolving] = useState<boolean>(false);
  const [bannerError, setBannerError] = useState<string | null>(null);
  const [bannerInfo, setBannerInfo] = useState<string | null>(null);

  const [user, setUser] = useState<User | null>(null);
  const [authReady, setAuthReady] = useState<boolean>(false);
  const [historyItems, setHistoryItems] = useState<TimetableHistoryItem[]>(() =>
    loadLocalHistory()
  );
  const [activeSnapshotId, setActiveSnapshotId] = useState<string | null>(null);
  const [isSyncingHistory, setIsSyncingHistory] = useState<boolean>(false);

  const userRef = useRef<User | null>(null);
  userRef.current = user;

  useEffect(() => {
    const unsub = onAuthStateChanged(auth, (nextUser) => {
      setUser(nextUser);
      setAuthReady(true);
    });
    return unsub;
  }, []);

  useEffect(() => {
    if (!authReady) return;
    if (!user || !user.emailVerified) {
      setHistoryItems(loadLocalHistory());
      return;
    }
    let cancelled = false;
    setIsSyncingHistory(true);
    loadCloudHistory(user)
      .then((cloudItems) => {
        if (cancelled) return;
        const cloudIds = new Set(cloudItems.map((c) => c.id));
        const localOnly = loadLocalHistory().filter((l) => !cloudIds.has(l.id));
        setHistoryItems([...cloudItems, ...localOnly]);
      })
      .catch((err) => {
        if (!cancelled) {
          setBannerError(`Cloud history sync warning: ${formatUiError(err)}`);
        }
      })
      .finally(() => {
        if (!cancelled) setIsSyncingHistory(false);
      });
    return () => {
      cancelled = true;
    };
  }, [authReady, user]);

  const recordRunInHistory = useCallback(
    async (
      targetProblem: TimetableProblem,
      solveRes: TimetableResult,
      sourceLabel: string
    ) => {
      if (solveRes.status === "CANCELLED") return;
      const snap = buildSnapshotFromRun(
        targetProblem,
        solveRes,
        sourceLabel,
        undefined,
        userRef.current?.uid || "local"
      );
      try {
        const saved = await saveSnapshot(userRef.current, snap);
        setActiveSnapshotId(saved.id);
        setHistoryItems((prev) => [saved, ...prev.filter((x) => x.id !== saved.id)]);
      } catch (err) {
        // Keep local copy even if cloud save raises
        setHistoryItems((prev) => [snap, ...prev.filter((x) => x.id !== snap.id)]);
        setBannerError(`Saved locally; cloud sync error: ${formatUiError(err)}`);
      }
    },
    []
  );

  const runFeasibility = useCallback(
    async (targetProblem: TimetableProblem, divisions: string[]) => {
      try {
        const res = await fetch("/api/timetable/feasibility", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            problem: targetProblem,
            selected_classes: divisions,
          }),
        });
        const data = (await res.json()) as FeasibilityReport;
        if (res.ok) setFeasibility(data);
      } catch {
        // Non-blocking diagnostic refresh
      }
    },
    []
  );

  const runSolve = useCallback(
    async (
      targetProblem: TimetableProblem,
      divisions: string[],
      sourceLabel = "Manual Generate",
      saveToHistory = true
    ) => {
      const jobId = crypto.randomUUID();
      setActiveJobId(jobId);
      setIsSolving(true);
      setBannerError(null);
      setBannerInfo(null);
      try {
        const res = await fetch("/api/timetable/solve", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            problem: targetProblem,
            selected_classes: divisions,
            job_id: jobId,
          }),
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.error || "Solver request failed");
        const solveRes = data.result as TimetableResult;
        setResult(solveRes);
        if (solveRes.feasibility) setFeasibility(solveRes.feasibility);
        if (solveRes.status !== "FEASIBLE") {
          setBannerError(solveRes.message);
        } else {
          setBannerInfo(solveRes.message);
        }
        if (saveToHistory) {
          await recordRunInHistory(targetProblem, solveRes, sourceLabel);
        }
      } catch (err) {
        setBannerError((err as Error).message);
      } finally {
        setIsSolving(false);
        setActiveJobId(null);
      }
    },
    [recordRunInHistory]
  );

  useEffect(() => {
    let mounted = true;
    async function init() {
      try {
        const res = await fetch("/api/sample-dataset");
        const data = await res.json();
        if (!res.ok) throw new Error(data.error || "Failed to load dataset");
        if (!mounted) return;
        const loadedProblem = data.problem as TimetableProblem;
        const allIds = loadedProblem.classes.map((c) => c.id);
        setProblem(loadedProblem);
        setSampleSql(data.sql_dump || "");
        setConstraints(data.constraints || []);
        setSelectedDivisions(allIds);
        setIsLoading(false);
        const shouldSaveInitial = loadLocalHistory().length === 0;
        await runSolve(loadedProblem, allIds, "DS Baseline", shouldSaveInitial);
      } catch (err) {
        if (mounted) {
          setBannerError((err as Error).message);
          setIsLoading(false);
        }
      }
    }
    init();
    return () => {
      mounted = false;
    };
  }, [runSolve]);

  async function handleCancel() {
    if (!activeJobId) return;
    await fetch(`/api/timetable/cancel/${activeJobId}`, { method: "POST" });
  }

  function toggleDivision(cid: string) {
    setSelectedDivisions((prev) => {
      const next = prev.includes(cid) ? prev.filter((x) => x !== cid) : [...prev, cid];
      return next.length > 0 ? next : [cid];
    });
  }

  async function handleGoogleSignIn() {
    setBannerError(null);
    try {
      await signInWithGoogleAccount();
    } catch (err) {
      setBannerError(`Google Sign-In failed: ${(err as Error).message}`);
    }
  }

  async function handleSyncLocalToCloud() {
    if (!user || !user.emailVerified) return;
    setIsSyncingHistory(true);
    setBannerError(null);
    try {
      const localItems = historyItems.filter((item) => item.storage === "local");
      const uploaded: TimetableHistoryItem[] = [];
      for (const item of localItems) {
        const saved = await saveSnapshot(user, item);
        uploaded.push(saved);
      }
      const byId = new Map(uploaded.map((u) => [u.id, u]));
      setHistoryItems((prev) => prev.map((x) => byId.get(x.id) ?? x));
      setBannerInfo(`Synced ${uploaded.length} timetable snapshot(s) to Firestore.`);
    } catch (err) {
      setBannerError(`Sync failed: ${formatUiError(err)}`);
    } finally {
      setIsSyncingHistory(false);
    }
  }

  function handleRestoreSnapshot(item: TimetableHistoryItem, andSolve: boolean) {
    const nextDivs = item.problem.classes.map((c) => c.id);
    setProblem(item.problem);
    setSelectedDivisions(nextDivs);
    setActiveSnapshotId(item.id);
    setActiveTab("schedule");
    setBannerError(null);
    if (andSolve) {
      runSolve(item.problem, nextDivs, `Re-Solve: ${item.title}`);
    } else {
      setResult(item.result);
      if (item.result.feasibility) setFeasibility(item.result.feasibility);
      setBannerInfo(`Restored saved timetable "${item.title}" from history.`);
    }
  }

  async function handleRenameSnapshot(item: TimetableHistoryItem, nextTitle: string) {
    try {
      const updated = await renameHistoryItem(user, item, nextTitle);
      setHistoryItems((prev) => prev.map((x) => (x.id === item.id ? updated : x)));
    } catch (err) {
      setBannerError(formatUiError(err));
    }
  }

  async function handleDeleteSnapshot(item: TimetableHistoryItem) {
    try {
      await deleteHistoryItem(user, item);
      setHistoryItems((prev) => prev.filter((x) => x.id !== item.id));
      if (activeSnapshotId === item.id) setActiveSnapshotId(null);
    } catch (err) {
      setBannerError(formatUiError(err));
    }
  }

  function handleExportJson() {
    if (!result) return;
    const blob = new Blob([JSON.stringify(result, null, 2)], {
      type: "application/json",
    });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "college_timetable.json";
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  function handleExportCsv() {
    if (!result || result.sessions.length === 0) return;
    const header = [
      "class_id",
      "day_name",
      "start_period",
      "duration",
      "subject_code",
      "subject_name",
      "session_type",
      "batch_id",
      "teacher_id",
      "teacher_name",
      "room_id",
    ];
    const rows = result.sessions.map((s) =>
      [
        s.class_id,
        s.day_name,
        s.start_period + 1,
        s.duration,
        s.subject_code,
        `"${s.subject_name.replace(/"/g, '""')}"`,
        s.session_type,
        s.batch_id ?? "",
        s.teacher_id,
        `"${s.teacher_name.replace(/"/g, '""')}"`,
        s.room_id,
      ].join(",")
    );
    const blob = new Blob([[header.join(","), ...rows].join("\n")], {
      type: "text/csv",
    });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "college_timetable.csv";
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  if (isLoading || !problem) {
    return (
      <div className="min-h-screen bg-slate-50 flex items-center justify-center p-6">
        <div className="bg-white border border-slate-200 rounded-lg p-6 w-full max-w-md space-y-3">
          <div className="h-5 w-48 bg-slate-200 rounded animate-pulse" />
          <div className="h-4 w-full bg-slate-100 rounded animate-pulse" />
          <div className="h-4 w-3/4 bg-slate-100 rounded animate-pulse" />
        </div>
      </div>
    );
  }

  const navItems: Array<{ id: NavTab; label: string; icon: typeof CalendarDays }> = [
    { id: "schedule", label: "Timetable Grid", icon: CalendarDays },
    { id: "timing", label: "Time & Breaks", icon: Clock },
    { id: "ingestion", label: "Data Ingestion", icon: FileInput },
    { id: "workloads", label: "Admin & Loads", icon: Layers },
    { id: "history", label: `History (${historyItems.length})`, icon: History },
    { id: "constraints", label: "Constraint Audit", icon: CheckSquare },
  ];

  return (
    <div className="min-h-screen bg-slate-50 text-slate-900 flex flex-col lg:flex-row">
      <aside className="w-full lg:w-64 bg-white border-b lg:border-b-0 lg:border-r border-slate-200 shrink-0 flex flex-col">
        <div className="px-5 py-4 border-b border-slate-200 flex items-center justify-between gap-2">
          <div className="text-base font-bold font-display tracking-tight text-slate-900 whitespace-nowrap">
            NexusGrid
          </div>
          {user ? (
            <button
              type="button"
              onClick={() => signOutAccount()}
              title={`Signed in as ${user.email ?? user.uid}`}
              className="inline-flex items-center gap-1 text-[11px] text-slate-600 hover:text-slate-900"
            >
              <Cloud className="w-3.5 h-3.5 text-emerald-600" />
              <LogOut className="w-3 h-3" />
            </button>
          ) : (
            <button
              type="button"
              onClick={handleGoogleSignIn}
              className="inline-flex items-center gap-1 text-[11px] font-medium text-blue-700 hover:text-blue-800 whitespace-nowrap"
            >
              <Cloud className="w-3.5 h-3.5" />
              Cloud Sync
            </button>
          )}
        </div>

        <nav className="p-3 space-y-1 flex lg:flex-col overflow-x-auto">
          {navItems.map((item) => {
            const Icon = item.icon;
            const active = activeTab === item.id;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => setActiveTab(item.id)}
                className={`flex items-center gap-2.5 px-3 py-2 text-sm font-medium rounded-md transition-colors whitespace-nowrap shrink-0 ${
                  active
                    ? "bg-blue-50 text-blue-800"
                    : "text-slate-600 hover:text-slate-900 hover:bg-slate-50"
                }`}
              >
                <Icon className="w-4 h-4 shrink-0" />
                <span>{item.label}</span>
              </button>
            );
          })}
        </nav>

        <div className="hidden lg:block px-4 py-4 mt-auto border-t border-slate-200 space-y-3">
          <div className="text-xs font-semibold text-slate-700">
            Active Divisions ({selectedDivisions.length}/{problem.classes.length})
          </div>
          <div className="space-y-1.5 max-h-56 overflow-y-auto pr-1">
            {problem.classes.map((cls) => {
              const checked = selectedDivisions.includes(cls.id);
              return (
                <label
                  key={cls.id}
                  className="flex items-center justify-between text-xs text-slate-700 cursor-pointer select-none"
                >
                  <span className="flex items-center gap-2">
                    <input
                      type="checkbox"
                      checked={checked}
                      onChange={() => toggleDivision(cls.id)}
                      className="rounded border-slate-300 text-blue-700 focus:ring-blue-600"
                    />
                    <span className="font-mono font-medium">{cls.id}</span>
                  </span>
                  <span className="text-slate-400 font-mono tabular-nums">
                    {cls.strength}
                  </span>
                </label>
              );
            })}
          </div>
          {user && (
            <div className="pt-2 border-t border-slate-100 text-[11px] text-slate-500 truncate">
              Synced: {user.email}
            </div>
          )}
        </div>
      </aside>

      <div className="flex-1 min-w-0 flex flex-col">
        <header className="bg-white border-b border-slate-200 px-6 py-3.5 flex flex-wrap items-center justify-between gap-4">
          <div className="flex items-center gap-2 text-sm text-slate-600 min-w-0">
            <span className="font-medium text-slate-900 whitespace-nowrap">
              Academic Scheduler
            </span>
            <span aria-hidden="true">/</span>
            <span className="truncate">
              {navItems.find((n) => n.id === activeTab)?.label}
            </span>
            {result?.verification && (
              <>
                <span aria-hidden="true">·</span>
                <span
                  className={`font-mono tabular-nums text-xs font-medium whitespace-nowrap ${
                    result.verification.is_feasible ? "text-emerald-700" : "text-rose-700"
                  }`}
                >
                  {result.verification.passed_count}/{result.verification.total_constraints} constraints verified
                </span>
              </>
            )}
          </div>

          <div className="flex items-center gap-2.5 shrink-0">
            {result && result.sessions.length > 0 && (
              <>
                <button
                  type="button"
                  onClick={handleExportCsv}
                  className="inline-flex items-center gap-1.5 px-3 py-2 text-xs font-medium text-slate-700 bg-white border border-slate-200 rounded-md hover:bg-slate-50 transition-colors whitespace-nowrap shrink-0"
                >
                  <Download className="w-3.5 h-3.5" />
                  Export CSV
                </button>
                <button
                  type="button"
                  onClick={handleExportJson}
                  className="inline-flex items-center gap-1.5 px-3 py-2 text-xs font-medium text-slate-700 bg-white border border-slate-200 rounded-md hover:bg-slate-50 transition-colors whitespace-nowrap shrink-0"
                >
                  <Download className="w-3.5 h-3.5" />
                  Export JSON
                </button>
              </>
            )}

            {isSolving ? (
              <button
                type="button"
                onClick={handleCancel}
                className="inline-flex items-center gap-1.5 px-4 py-2 text-xs font-medium text-white bg-rose-700 rounded-md hover:bg-rose-800 transition-colors whitespace-nowrap shrink-0"
              >
                <Square className="w-3.5 h-3.5" />
                Cancel Solve
              </button>
            ) : (
              <button
                type="button"
                onClick={() => runSolve(problem, selectedDivisions, "Manual Generate")}
                className="inline-flex items-center gap-1.5 px-4 py-2 text-xs font-medium text-white bg-blue-700 rounded-md hover:bg-blue-800 transition-colors whitespace-nowrap shrink-0"
              >
                <Play className="w-3.5 h-3.5" />
                Generate Timetable
              </button>
            )}
          </div>
        </header>

        <main className="p-6 space-y-5 max-w-[1440px] w-full mx-auto">
          {bannerError && (
            <div className="bg-rose-50 border border-rose-200 rounded-lg px-4 py-3 text-sm text-rose-800">
              {bannerError}
            </div>
          )}
          {bannerInfo && !bannerError && (
            <div className="bg-white border border-slate-200 rounded-lg px-4 py-3 flex flex-wrap items-center justify-between gap-2 text-xs text-slate-700">
              <span>{bannerInfo}</span>
              {result && (
                <span className="font-mono tabular-nums text-slate-500">
                  {result.metrics.variables_count} vars · {result.metrics.nodes_explored} nodes · {result.metrics.backtracks} backtracks · {result.metrics.elapsed_ms} ms
                </span>
              )}
            </div>
          )}

          {activeTab === "schedule" && (
            <TimetableGrid
              problem={problem}
              sessions={result?.sessions ?? []}
              isSolving={isSolving}
              onGenerate={() => runSolve(problem, selectedDivisions, "Manual Generate")}
            />
          )}

          {activeTab === "timing" && (
            <TimeBreaksPanel
              problem={problem}
              isSolving={isSolving}
              onSaveConfig={(nextConfig: ScheduleConfig, divMaxDaily: number | null, andSolve: boolean) => {
                const updated: TimetableProblem = {
                  ...problem,
                  config: nextConfig,
                  classes:
                    divMaxDaily !== null
                      ? problem.classes.map((c) => ({ ...c, max_daily_hours: divMaxDaily }))
                      : problem.classes,
                };
                setProblem(updated);
                setBannerError(null);
                setBannerInfo(
                  `Updated schedule timing: ${nextConfig.days.length} days · ${nextConfig.periods_per_day} slots/day · ${nextConfig.break_periods.length} break(s).`
                );
                if (andSolve) {
                  setActiveTab("schedule");
                  runSolve(updated, selectedDivisions, "Timing & Breaks Update");
                } else {
                  runFeasibility(updated, selectedDivisions);
                }
              }}
            />
          )}

          {activeTab === "ingestion" && (
            <IngestionPanel
              problem={problem}
              sampleSql={sampleSql}
              onApplyProblem={(nextProb, msg, andSolve, sourceLabel) => {
                const nextDivs = nextProb.classes.map((c) => c.id);
                setProblem(nextProb);
                setSelectedDivisions(nextDivs);
                setBannerInfo(msg);
                setBannerError(null);
                if (andSolve) {
                  setActiveTab("schedule");
                  runSolve(nextProb, nextDivs, sourceLabel || "Imported Load");
                } else {
                  runFeasibility(nextProb, nextDivs);
                }
              }}
            />
          )}

          {activeTab === "workloads" && (
            <WorkloadInspector
              problem={problem}
              sessions={result?.sessions ?? []}
              isSolving={isSolving}
              onUpdateProblem={(nextProb, notice, andSolve) => {
                const nextIds = nextProb.classes.map((c) => c.id);
                const preserved = selectedDivisions.filter((id) => nextIds.includes(id));
                const newlyAdded = nextIds.filter((id) => !problem.classes.some((c) => c.id === id));
                const nextDivs = [...new Set([...preserved, ...newlyAdded])];
                const resolvedDivs = nextDivs.length > 0 ? nextDivs : nextIds;
                setProblem(nextProb);
                setSelectedDivisions(resolvedDivs);
                setBannerError(null);
                setBannerInfo(notice);
                if (andSolve) {
                  setActiveTab("schedule");
                  runSolve(nextProb, resolvedDivs, "Admin Edit");
                } else {
                  runFeasibility(nextProb, resolvedDivs);
                }
              }}
            />
          )}

          {activeTab === "history" && (
            <HistoryPanel
              items={historyItems}
              activeSnapshotId={activeSnapshotId}
              user={user}
              isSyncing={isSyncingHistory}
              onRestoreSnapshot={handleRestoreSnapshot}
              onRenameSnapshot={handleRenameSnapshot}
              onDeleteSnapshot={handleDeleteSnapshot}
              onSyncLocalToCloud={handleSyncLocalToCloud}
              onSignIn={handleGoogleSignIn}
            />
          )}

          {activeTab === "constraints" && (
            <ConstraintAudit
              constraints={constraints}
              feasibility={feasibility}
              verification={result?.verification ?? null}
              metrics={result?.metrics ?? null}
              onRunFeasibility={() => runFeasibility(problem, selectedDivisions)}
            />
          )}
        </main>
      </div>
    </div>
  );
}
