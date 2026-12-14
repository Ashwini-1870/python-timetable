import { useMemo, useState } from "react";
import type { ScheduledSession, TimetableProblem } from "../types/timetable";

type ViewMode = "class" | "teacher" | "room";

interface TimetableGridProps {
  problem: TimetableProblem;
  sessions: ScheduledSession[];
  isSolving: boolean;
  onGenerate: () => void;
}

export function TimetableGrid({
  problem,
  sessions,
  isSolving,
  onGenerate,
}: TimetableGridProps) {
  const [viewMode, setViewMode] = useState<ViewMode>("class");
  const [selectedClassId, setSelectedClassId] = useState<string>(
    problem.classes[0]?.id ?? "FY-DS"
  );
  const [selectedTeacherId, setSelectedTeacherId] = useState<string>(
    problem.teachers[0]?.id ?? "T01"
  );
  const [selectedRoomId, setSelectedRoomId] = useState<string>(
    problem.rooms[0]?.id ?? "CR-101"
  );

  const activeClassId = problem.classes.some((c) => c.id === selectedClassId)
    ? selectedClassId
    : (problem.classes[0]?.id ?? "");
  const activeTeacherId = problem.teachers.some((t) => t.id === selectedTeacherId)
    ? selectedTeacherId
    : (problem.teachers[0]?.id ?? "");
  const activeRoomId = problem.rooms.some((r) => r.id === selectedRoomId)
    ? selectedRoomId
    : (problem.rooms[0]?.id ?? "");

  const filteredSessions = useMemo(() => {
    if (viewMode === "class") {
      return sessions.filter((s) => s.class_id === activeClassId);
    }
    if (viewMode === "teacher") {
      return sessions.filter((s) => s.teacher_id === activeTeacherId);
    }
    return sessions.filter((s) => s.room_id === activeRoomId);
  }, [sessions, viewMode, activeClassId, activeTeacherId, activeRoomId]);

  // Map (day, period) -> sessions starting or spanning this period
  const cellMap = useMemo(() => {
    const map = new Map<string, ScheduledSession[]>();
    for (const s of filteredSessions) {
      for (let off = 0; off < s.duration; off++) {
        const key = `${s.day}:${s.start_period + off}`;
        const list = map.get(key) ?? [];
        list.push(s);
        map.set(key, list);
      }
    }
    return map;
  }, [filteredSessions]);

  const days = problem.config.days;
  const periodsPerDay = problem.config.periods_per_day;
  const breakSet = new Set(problem.config.break_periods);

  if (sessions.length === 0) {
    return (
      <div className="bg-white border border-slate-200 rounded-lg p-10 text-center">
        <h2 className="text-base font-semibold text-slate-900">
          No timetable generated yet
        </h2>
        <p className="mt-1.5 text-sm text-slate-600 max-w-lg mx-auto">
          Run the deterministic CSP scheduler to assign lectures and parallel 2-hour batch practicals across{" "}
          <span className="font-mono tabular-nums">{problem.classes.length}</span> divisions while enforcing all 20 hard constraints.
        </p>
        <div className="mt-5">
          <button
            type="button"
            onClick={onGenerate}
            disabled={isSolving}
            className="px-4 py-2 text-sm font-medium text-white bg-blue-700 rounded-md hover:bg-blue-800 disabled:opacity-50 transition-colors whitespace-nowrap"
          >
            {isSolving ? "Solving..." : "Generate Timetable"}
          </button>
        </div>
      </div>
    );
  }

  const totalWeeklyHours = filteredSessions.reduce((acc, s) => acc + s.duration, 0);
  const practicalSessionsCount = filteredSessions.filter((s) => s.session_type === "PRACTICAL").length;
  const lectureSessionsCount = filteredSessions.filter((s) => s.session_type === "LECTURE").length;

  return (
    <div className="space-y-4">
      <div className="bg-white border border-slate-200 rounded-lg p-4 flex flex-wrap items-center justify-between gap-4">
        <div className="flex flex-wrap items-center gap-3">
          <div className="inline-flex items-center p-1 bg-slate-100 rounded-md">
            {(["class", "teacher", "room"] as const).map((mode) => (
              <button
                key={mode}
                type="button"
                onClick={() => setViewMode(mode)}
                className={`px-3 py-1.5 text-xs font-medium rounded transition-colors whitespace-nowrap shrink-0 ${
                  viewMode === mode
                    ? "bg-white text-slate-900 shadow-xs"
                    : "text-slate-600 hover:text-slate-900"
                }`}
              >
                {mode === "class"
                  ? "By Division"
                  : mode === "teacher"
                    ? "By Faculty"
                    : "By Room / Lab"}
              </button>
            ))}
          </div>

          {viewMode === "class" && (
            <div className="flex flex-wrap items-center gap-1">
              {problem.classes.map((cls) => (
                <button
                  key={cls.id}
                  type="button"
                  onClick={() => setSelectedClassId(cls.id)}
                  className={`px-2.5 py-1.5 text-xs font-medium rounded border transition-colors whitespace-nowrap shrink-0 ${
                    activeClassId === cls.id
                      ? "bg-blue-700 text-white border-blue-700"
                      : "bg-white text-slate-700 border-slate-200 hover:bg-slate-50"
                  }`}
                >
                  {cls.id}
                </button>
              ))}
            </div>
          )}

          {viewMode === "teacher" && (
            <select
              value={activeTeacherId}
              onChange={(e) => setSelectedTeacherId(e.target.value)}
              aria-label="Select faculty member"
              className="px-3 py-1.5 text-xs font-medium bg-white border border-slate-200 rounded-md text-slate-800 focus:outline-none focus:ring-2 focus:ring-blue-600"
            >
              {problem.teachers.map((t) => (
                <option key={t.id} value={t.id}>
                  {t.id} · {t.name}
                </option>
              ))}
            </select>
          )}

          {viewMode === "room" && (
            <select
              value={activeRoomId}
              onChange={(e) => setSelectedRoomId(e.target.value)}
              aria-label="Select room or laboratory"
              className="px-3 py-1.5 text-xs font-medium bg-white border border-slate-200 rounded-md text-slate-800 focus:outline-none focus:ring-2 focus:ring-blue-600"
            >
              {problem.rooms.map((r) => (
                <option key={r.id} value={r.id}>
                  {r.id} · {r.name} ({r.room_type === "LABORATORY" ? "Lab" : "Class"})
                </option>
              ))}
            </select>
          )}
        </div>

        <div className="flex items-center gap-2 text-xs text-slate-600 font-mono tabular-nums">
          <span>{lectureSessionsCount} lectures</span>
          <span aria-hidden="true">·</span>
          <span>{practicalSessionsCount} lab sessions</span>
          <span aria-hidden="true">·</span>
          <span>{totalWeeklyHours} total hrs</span>
        </div>
      </div>

      <div className="bg-white border border-slate-200 rounded-lg overflow-x-auto">
        <table className="w-full border-collapse min-w-[920px]">
          <thead>
            <tr className="bg-slate-50 border-b border-slate-200">
              <th className="w-36 px-3 py-2.5 text-left text-xs font-semibold text-slate-700 border-r border-slate-200">
                Period
              </th>
              {days.map((dayName) => (
                <th
                  key={dayName}
                  className="px-3 py-2.5 text-left text-xs font-semibold text-slate-700 border-r last:border-r-0 border-slate-200"
                >
                  {dayName}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {Array.from({ length: periodsPerDay }, (_, periodIdx) => {
              const pLabel =
                problem.config.period_labels[periodIdx] ?? `Period ${periodIdx + 1}`;
              const isBreak = breakSet.has(periodIdx);

              if (isBreak) {
                return (
                  <tr
                    key={periodIdx}
                    className="bg-slate-100/80 border-b border-slate-200"
                  >
                    <td className="px-3 py-2 text-xs font-mono tabular-nums text-slate-600 border-r border-slate-200 whitespace-nowrap">
                      {pLabel}
                    </td>
                    <td
                      colSpan={days.length}
                      className="px-3 py-2 text-center text-xs font-medium text-slate-500"
                    >
                      Recess / Lunch Break
                    </td>
                  </tr>
                );
              }

              return (
                <tr
                  key={periodIdx}
                  className="border-b last:border-b-0 border-slate-200 align-top"
                >
                  <td className="px-3 py-2.5 text-xs font-mono tabular-nums text-slate-600 border-r border-slate-200 bg-slate-50/50 whitespace-nowrap">
                    <div className="font-medium text-slate-800">P{periodIdx + 1}</div>
                    <div className="text-[11px] text-slate-500">{pLabel}</div>
                  </td>
                  {days.map((_, dayIdx) => {
                    const slotItems = cellMap.get(`${dayIdx}:${periodIdx}`) ?? [];
                    const isContinuationOnly =
                      slotItems.length > 0 &&
                      slotItems.every((s) => s.start_period < periodIdx);

                    return (
                      <td
                        key={`${dayIdx}-${periodIdx}`}
                        className={`p-2 border-r last:border-r-0 border-slate-200 min-w-[155px] ${
                          isContinuationOnly ? "bg-sky-50/30" : ""
                        }`}
                      >
                        {slotItems.length === 0 ? (
                          <div className="h-12 flex items-center justify-center text-xs text-slate-300">
                            —
                          </div>
                        ) : (
                          <div className="space-y-1.5">
                            {slotItems.map((sess) => {
                              const isContinuation = sess.start_period < periodIdx;
                              const isLab = sess.session_type === "PRACTICAL";
                              return (
                                <div
                                  key={`${sess.variable_id}-${periodIdx}`}
                                  className={`p-2 rounded border text-xs ${
                                    isLab
                                      ? "bg-sky-50 border-sky-200 text-slate-900"
                                      : sess.is_fixed
                                        ? "bg-amber-50 border-amber-200 text-slate-900"
                                        : "bg-slate-50 border-slate-200 text-slate-900"
                                  }`}
                                >
                                  <div className="flex items-center justify-between gap-1 font-medium">
                                    <span className="truncate">
                                      {sess.subject_code}
                                      {sess.batch_id ? ` · ${sess.batch_id.split("-").pop()}` : ""}
                                    </span>
                                    <span className="font-mono tabular-nums text-[11px] text-slate-600 shrink-0">
                                      {isContinuation ? "cont." : isLab ? "2h lab" : "1h"}
                                    </span>
                                  </div>
                                  <div className="mt-0.5 text-[11px] text-slate-600 truncate">
                                    {sess.subject_name}
                                  </div>
                                  <div className="mt-1 flex items-center gap-1.5 text-[11px] text-slate-500 font-mono tabular-nums truncate">
                                    <span>
                                      {viewMode === "class" ? sess.teacher_id : sess.class_id}
                                    </span>
                                    <span aria-hidden="true">·</span>
                                    <span>{sess.room_id}</span>
                                    {sess.is_fixed && (
                                      <>
                                        <span aria-hidden="true">·</span>
                                        <span className="text-amber-700 font-sans font-medium">
                                          Fixed
                                        </span>
                                      </>
                                    )}
                                  </div>
                                </div>
                              );
                            })}
                          </div>
                        )}
                      </td>
                    );
                  })}
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}
