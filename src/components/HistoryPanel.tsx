import { useState } from "react";
import { Cloud, Download, History, Pencil, Play, RotateCcw, Trash2, UploadCloud } from "lucide-react";
import type { User } from "firebase/auth";
import type { TimetableHistoryItem } from "../lib/historyStore";

interface HistoryPanelProps {
  items: TimetableHistoryItem[];
  activeSnapshotId: string | null;
  user: User | null;
  isSyncing: boolean;
  onRestoreSnapshot: (item: TimetableHistoryItem, andSolve: boolean) => void;
  onRenameSnapshot: (item: TimetableHistoryItem, nextTitle: string) => void;
  onDeleteSnapshot: (item: TimetableHistoryItem) => void;
  onSyncLocalToCloud: () => void;
  onSignIn: () => void;
}

export function HistoryPanel({
  items,
  activeSnapshotId,
  user,
  isSyncing,
  onRestoreSnapshot,
  onRenameSnapshot,
  onDeleteSnapshot,
  onSyncLocalToCloud,
  onSignIn,
}: HistoryPanelProps) {
  const [editingId, setEditingId] = useState<string | null>(null);
  const [draftTitle, setDraftTitle] = useState<string>("");

  const localOnlyCount = items.filter((x) => x.storage === "local").length;

  function exportItemJson(item: TimetableHistoryItem) {
    const blob = new Blob(
      [JSON.stringify({ title: item.title, problem: item.problem, result: item.result }, null, 2)],
      { type: "application/json" }
    );
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${item.id}.json`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  return (
    <div className="space-y-5">
      <div className="bg-white border border-slate-200 rounded-lg px-5 py-4 flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="text-sm font-semibold text-slate-900 flex items-center gap-2">
            <History className="w-4 h-4 text-blue-700" />
            Generated Timetable History ({items.length})
          </h2>
          <p className="mt-0.5 text-xs text-slate-600">
            Every generated timetable snapshot—including timings, breaks, workloads, and verified sessions—is saved automatically for instant restore.
          </p>
        </div>

        <div className="flex items-center gap-2.5 shrink-0">
          {!user ? (
            <button
              type="button"
              onClick={onSignIn}
              className="inline-flex items-center gap-1.5 px-3.5 py-2 text-xs font-medium text-white bg-blue-700 hover:bg-blue-800 rounded-md transition-colors whitespace-nowrap"
            >
              <Cloud className="w-3.5 h-3.5" />
              Sign in with Google to Sync Cloud History
            </button>
          ) : (
            localOnlyCount > 0 && (
              <button
                type="button"
                disabled={isSyncing}
                onClick={onSyncLocalToCloud}
                className="inline-flex items-center gap-1.5 px-3.5 py-2 text-xs font-medium text-slate-700 bg-white border border-slate-200 hover:bg-slate-50 rounded-md transition-colors whitespace-nowrap"
              >
                <UploadCloud className="w-3.5 h-3.5 text-blue-700" />
                {isSyncing ? "Syncing..." : `Sync ${localOnlyCount} Local Run(s) to Cloud`}
              </button>
            )
          )}
        </div>
      </div>

      {items.length === 0 ? (
        <div className="bg-white border border-slate-200 rounded-lg p-10 text-center text-sm text-slate-500">
          No timetables recorded yet. Generate a timetable or upload a teaching load to create your first history snapshot.
        </div>
      ) : (
        <div className="bg-white border border-slate-200 rounded-lg overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-xs text-left border-collapse">
              <thead className="bg-slate-50 border-b border-slate-200 text-slate-600">
                <tr>
                  <th className="px-4 py-2.5 font-medium">Run Label</th>
                  <th className="px-4 py-2.5 font-medium">Source</th>
                  <th className="px-4 py-2.5 font-medium">Scope & Load</th>
                  <th className="px-4 py-2.5 font-medium">Outcome</th>
                  <th className="px-4 py-2.5 font-medium">Saved At</th>
                  <th className="px-4 py-2.5 font-medium text-right">Actions</th>
                </tr>
              </thead>
              <tbody>
                {items.map((item) => {
                  const isActive = item.id === activeSnapshotId;
                  const isEditing = editingId === item.id;
                  return (
                    <tr
                      key={item.id}
                      className={`border-b last:border-b-0 border-slate-100 ${
                        isActive ? "bg-blue-50/40" : "hover:bg-slate-50/70"
                      }`}
                    >
                      <td className="px-4 py-3 min-w-[220px]">
                        {isEditing ? (
                          <form
                            className="flex items-center gap-1.5"
                            onSubmit={(e) => {
                              e.preventDefault();
                              onRenameSnapshot(item, draftTitle);
                              setEditingId(null);
                            }}
                          >
                            <input
                              type="text"
                              value={draftTitle}
                              onChange={(e) => setDraftTitle(e.target.value)}
                              maxLength={120}
                              autoFocus
                              className="px-2 py-1 text-xs bg-white border border-blue-400 rounded w-full focus:outline-none"
                            />
                            <button
                              type="submit"
                              className="px-2 py-1 text-[11px] font-medium bg-blue-700 text-white rounded"
                            >
                              Save
                            </button>
                          </form>
                        ) : (
                          <div className="flex items-center gap-2">
                            <span className="font-semibold text-slate-900">{item.title}</span>
                            {isActive && (
                              <span className="text-[11px] font-medium text-blue-700">
                                · Active
                              </span>
                            )}
                            <button
                              type="button"
                              aria-label={`Rename ${item.title}`}
                              onClick={() => {
                                setEditingId(item.id);
                                setDraftTitle(item.title);
                              }}
                              className="text-slate-400 hover:text-slate-700 p-0.5"
                            >
                              <Pencil className="w-3 h-3" />
                            </button>
                          </div>
                        )}
                        <div className="mt-0.5 text-[11px] text-slate-500 font-mono">
                          {item.storage === "cloud" ? "Cloud Firestore" : "Browser Local"} ·{" "}
                          {item.elapsedMs} ms
                        </div>
                      </td>

                      <td className="px-4 py-3 text-slate-700 whitespace-nowrap">
                        {item.sourceLabel}
                      </td>

                      <td className="px-4 py-3 font-mono tabular-nums text-slate-700 whitespace-nowrap">
                        {item.divisionCount} divs · {item.totalWeeklyHours}h · {item.sessionCount} sessions
                      </td>

                      <td className="px-4 py-3 whitespace-nowrap">
                        <span
                          className={`font-medium font-mono tabular-nums ${
                            item.status === "FEASIBLE" ? "text-emerald-700" : "text-rose-700"
                          }`}
                        >
                          {item.status} · {item.passedConstraints}/{item.totalConstraints}
                        </span>
                      </td>

                      <td className="px-4 py-3 font-mono tabular-nums text-slate-500 whitespace-nowrap">
                        {new Date(item.createdAtIso).toLocaleString()}
                      </td>

                      <td className="px-4 py-3 text-right whitespace-nowrap">
                        <div className="inline-flex items-center gap-1.5">
                          <button
                            type="button"
                            onClick={() => onRestoreSnapshot(item, false)}
                            className="inline-flex items-center gap-1 px-2.5 py-1 text-xs font-medium text-slate-700 bg-white border border-slate-200 rounded hover:bg-slate-50 transition-colors"
                            title="Load saved schedule and settings into grid"
                          >
                            <RotateCcw className="w-3 h-3" />
                            Restore
                          </button>
                          <button
                            type="button"
                            onClick={() => onRestoreSnapshot(item, true)}
                            className="inline-flex items-center gap-1 px-2.5 py-1 text-xs font-medium text-blue-700 bg-blue-50 border border-blue-200 rounded hover:bg-blue-100 transition-colors"
                            title="Load dataset and re-run CSP solver"
                          >
                            <Play className="w-3 h-3" />
                            Re-Solve
                          </button>
                          <button
                            type="button"
                            onClick={() => exportItemJson(item)}
                            aria-label={`Export ${item.title} JSON`}
                            className="p-1.5 text-slate-500 hover:text-slate-800 border border-slate-200 rounded bg-white hover:bg-slate-50"
                          >
                            <Download className="w-3.5 h-3.5" />
                          </button>
                          <button
                            type="button"
                            onClick={() => onDeleteSnapshot(item)}
                            aria-label={`Delete ${item.title}`}
                            className="p-1.5 text-slate-500 hover:text-rose-700 border border-slate-200 rounded bg-white hover:bg-rose-50"
                          >
                            <Trash2 className="w-3.5 h-3.5" />
                          </button>
                        </div>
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
