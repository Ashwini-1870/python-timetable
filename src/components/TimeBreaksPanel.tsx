import { useMemo, useState } from "react";
import { Clock, Plus, Trash2 } from "lucide-react";
import type { ScheduleConfig, TimetableProblem } from "../types/timetable";

interface BreakRule {
  id: string;
  label: string;
  afterTeachingPeriod: number;
  durationMinutes: number;
}

interface TimeBreaksPanelProps {
  problem: TimetableProblem;
  isSolving: boolean;
  onSaveConfig: (
    nextConfig: ScheduleConfig,
    applyDivisionMaxHours: number | null,
    andSolve: boolean
  ) => void;
}

const ALL_WEEKDAYS = [
  "Monday",
  "Tuesday",
  "Wednesday",
  "Thursday",
  "Friday",
  "Saturday",
];

function parseMinutes(hhmm: string): number {
  const [h, m] = hhmm.split(":").map((x) => parseInt(x, 10));
  if (Number.isNaN(h) || Number.isNaN(m)) return 9 * 60;
  return h * 60 + m;
}

function formatMinutes(total: number): string {
  const wrapped = ((total % 1440) + 1440) % 1440;
  const h = Math.floor(wrapped / 60);
  const m = wrapped % 60;
  return `${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}`;
}

function inferInitialBreaks(config: ScheduleConfig): {
  startTime: string;
  periodMinutes: number;
  teachingPeriods: number;
  breaks: BreakRule[];
} {
  const labels = config.period_labels;
  let startTime = "09:00";
  let periodMinutes = 60;
  if (labels.length > 0) {
    const match = labels[0].match(/^(\d{2}:\d{2})-(\d{2}:\d{2})/);
    if (match) {
      startTime = match[1];
      const diff = parseMinutes(match[2]) - parseMinutes(match[1]);
      if (diff >= 30 && diff <= 90) periodMinutes = diff;
    }
  }

  const breakSet = new Set(config.break_periods);
  const breaks: BreakRule[] = [];
  let teachingCount = 0;
  for (let i = 0; i < config.periods_per_day; i++) {
    if (breakSet.has(i)) {
      const raw = labels[i] ?? "Break";
      const timeMatch = raw.match(/^(\d{2}:\d{2})-(\d{2}:\d{2})\s*(?:\(([^)]+)\))?/);
      const dur = timeMatch
        ? Math.max(10, parseMinutes(timeMatch[2]) - parseMinutes(timeMatch[1]))
        : 60;
      const name = timeMatch?.[3]?.trim() || "Break";
      breaks.push({
        id: `brk-${i}`,
        label: name,
        afterTeachingPeriod: Math.max(1, teachingCount),
        durationMinutes: dur,
      });
    } else {
      teachingCount += 1;
    }
  }

  return {
    startTime,
    periodMinutes,
    teachingPeriods: Math.max(1, teachingCount),
    breaks,
  };
}

export function TimeBreaksPanel({
  problem,
  isSolving,
  onSaveConfig,
}: TimeBreaksPanelProps) {
  const initial = useMemo(() => inferInitialBreaks(problem.config), [problem.config]);

  const [days, setDays] = useState<string[]>(problem.config.days);
  const [startTime, setStartTime] = useState<string>(initial.startTime);
  const [periodMinutes, setPeriodMinutes] = useState<number>(initial.periodMinutes);
  const [teachingPeriods, setTeachingPeriods] = useState<number>(initial.teachingPeriods);
  const [breaks, setBreaks] = useState<BreakRule[]>(initial.breaks);
  const [maxDailyPracticals, setMaxDailyPracticals] = useState<number>(
    problem.config.max_daily_practicals_per_batch
  );
  const [timeoutSeconds, setTimeoutSeconds] = useState<number>(
    problem.config.timeout_seconds
  );
  const [divisionMaxDaily, setDivisionMaxDaily] = useState<number>(
    problem.classes[0]?.max_daily_hours ?? 7
  );
  const [applyToAllDivisions, setApplyToAllDivisions] = useState<boolean>(true);

  const computedTimeline = useMemo(() => {
    const slots: Array<{
      index: number;
      isBreak: boolean;
      label: string;
      timeRange: string;
      teachingNumber: number | null;
    }> = [];

    let cursor = parseMinutes(startTime);
    let slotIdx = 0;

    for (let tp = 1; tp <= teachingPeriods; tp++) {
      const tStart = formatMinutes(cursor);
      cursor += periodMinutes;
      const tEnd = formatMinutes(cursor);
      slots.push({
        index: slotIdx,
        isBreak: false,
        label: `Period ${tp}`,
        timeRange: `${tStart}-${tEnd}`,
        teachingNumber: tp,
      });
      slotIdx += 1;

      const matchingBreaks = breaks.filter((b) => b.afterTeachingPeriod === tp);
      for (const brk of matchingBreaks) {
        const bStart = formatMinutes(cursor);
        cursor += Math.max(5, brk.durationMinutes);
        const bEnd = formatMinutes(cursor);
        slots.push({
          index: slotIdx,
          isBreak: true,
          label: brk.label || "Break",
          timeRange: `${bStart}-${bEnd} (${brk.label || "Break"})`,
          teachingNumber: null,
        });
        slotIdx += 1;
      }
    }

    // Count non-overlapping 2-hour lab blocks per day
    const breakIndices = new Set(slots.filter((s) => s.isBreak).map((s) => s.index));
    let labBlocksPerDay = 0;
    let p = 0;
    while (p + 1 < slots.length) {
      if (!breakIndices.has(p) && !breakIndices.has(p + 1)) {
        labBlocksPerDay += 1;
        p += 2;
      } else {
        p += 1;
      }
    }

    return { slots, breakIndices, labBlocksPerDay };
  }, [startTime, periodMinutes, teachingPeriods, breaks]);

  function toggleDay(dayName: string) {
    setDays((prev) => {
      const exists = prev.includes(dayName);
      if (exists && prev.length <= 1) return prev;
      const next = exists ? prev.filter((d) => d !== dayName) : [...prev, dayName];
      return ALL_WEEKDAYS.filter((d) => next.includes(d));
    });
  }

  function addBreak() {
    setBreaks((prev) => [
      ...prev,
      {
        id: `brk-${Date.now()}`,
        label: prev.length === 0 ? "Lunch Break" : "Short Recess",
        afterTeachingPeriod: Math.min(Math.max(1, teachingPeriods - 1), prev.length === 0 ? 4 : 2),
        durationMinutes: prev.length === 0 ? 45 : 15,
      },
    ]);
  }

  function updateBreak(id: string, patch: Partial<BreakRule>) {
    setBreaks((prev) => prev.map((b) => (b.id === id ? { ...b, ...patch } : b)));
  }

  function removeBreak(id: string) {
    setBreaks((prev) => prev.filter((b) => b.id !== id));
  }

  function buildNextConfig(): ScheduleConfig {
    return {
      days,
      periods_per_day: computedTimeline.slots.length,
      period_labels: computedTimeline.slots.map((s) => s.timeRange),
      break_periods: computedTimeline.slots.filter((s) => s.isBreak).map((s) => s.index),
      max_daily_practicals_per_batch: Math.max(1, maxDailyPracticals),
      timeout_seconds: Math.max(1, timeoutSeconds),
    };
  }

  return (
    <div className="space-y-6">
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        <div className="lg:col-span-7 space-y-6">
          <section className="bg-white border border-slate-200 rounded-lg p-5 space-y-4">
            <div className="flex items-center justify-between gap-3">
              <div>
                <h2 className="text-sm font-semibold text-slate-900 flex items-center gap-2">
                  <Clock className="w-4 h-4 text-blue-700" />
                  College Timing & Working Days
                </h2>
                <p className="mt-0.5 text-xs text-slate-600">
                  Configure active days, start time, lecture duration, and daily period count.
                </p>
              </div>
            </div>

            <div>
              <div className="text-xs font-medium text-slate-700 mb-2">Working Days</div>
              <div className="flex flex-wrap gap-2">
                {ALL_WEEKDAYS.map((dayName) => {
                  const active = days.includes(dayName);
                  return (
                    <button
                      key={dayName}
                      type="button"
                      onClick={() => toggleDay(dayName)}
                      className={`px-3 py-1.5 text-xs font-medium rounded border transition-colors ${
                        active
                          ? "bg-blue-700 text-white border-blue-700"
                          : "bg-white text-slate-600 border-slate-200 hover:bg-slate-50"
                      }`}
                    >
                      {dayName.slice(0, 3)}
                    </button>
                  );
                })}
              </div>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-3 gap-4 pt-2">
              <label className="block space-y-1">
                <span className="text-xs font-medium text-slate-700">College Start Time</span>
                <input
                  type="time"
                  value={startTime}
                  onChange={(e) => setStartTime(e.target.value)}
                  className="w-full px-3 py-2 text-xs font-mono bg-white border border-slate-200 rounded-md focus:outline-none focus:ring-2 focus:ring-blue-600"
                />
              </label>

              <label className="block space-y-1">
                <span className="text-xs font-medium text-slate-700">Period Duration (min)</span>
                <input
                  type="number"
                  min={30}
                  max={90}
                  step={5}
                  value={periodMinutes}
                  onChange={(e) => setPeriodMinutes(Math.max(30, parseInt(e.target.value || "60", 10)))}
                  className="w-full px-3 py-2 text-xs font-mono tabular-nums bg-white border border-slate-200 rounded-md focus:outline-none focus:ring-2 focus:ring-blue-600"
                />
              </label>

              <label className="block space-y-1">
                <span className="text-xs font-medium text-slate-700">Teaching Periods / Day</span>
                <input
                  type="number"
                  min={4}
                  max={10}
                  value={teachingPeriods}
                  onChange={(e) => {
                    const nextTp = Math.min(10, Math.max(4, parseInt(e.target.value || "7", 10)));
                    setTeachingPeriods(nextTp);
                    setBreaks((prev) =>
                      prev.map((b) => ({
                        ...b,
                        afterTeachingPeriod: Math.min(b.afterTeachingPeriod, Math.max(1, nextTp - 1)),
                      }))
                    );
                  }}
                  className="w-full px-3 py-2 text-xs font-mono tabular-nums bg-white border border-slate-200 rounded-md focus:outline-none focus:ring-2 focus:ring-blue-600"
                />
              </label>
            </div>
          </section>

          <section className="bg-white border border-slate-200 rounded-lg p-5 space-y-4">
            <div className="flex items-center justify-between gap-3">
              <div>
                <h2 className="text-sm font-semibold text-slate-900">
                  Recess & Lunch Breaks
                </h2>
                <p className="mt-0.5 text-xs text-slate-600">
                  No lecture or 2-hour laboratory block will ever span across a break boundary.
                </p>
              </div>
              <button
                type="button"
                onClick={addBreak}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium text-slate-700 bg-slate-100 hover:bg-slate-200 rounded-md transition-colors whitespace-nowrap"
              >
                <Plus className="w-3.5 h-3.5" />
                Add Break
              </button>
            </div>

            {breaks.length === 0 ? (
              <div className="text-xs text-slate-500 py-4 text-center border border-dashed border-slate-200 rounded-md">
                No breaks configured. Click Add Break to insert a short recess or lunch interval.
              </div>
            ) : (
              <div className="space-y-3">
                {breaks.map((brk) => (
                  <div
                    key={brk.id}
                    className="grid grid-cols-1 sm:grid-cols-12 gap-3 items-end p-3 bg-slate-50 border border-slate-200 rounded-md"
                  >
                    <label className="sm:col-span-5 block space-y-1">
                      <span className="text-[11px] font-medium text-slate-600">Break Label</span>
                      <input
                        type="text"
                        value={brk.label}
                        onChange={(e) => updateBreak(brk.id, { label: e.target.value })}
                        className="w-full px-2.5 py-1.5 text-xs bg-white border border-slate-200 rounded focus:outline-none focus:ring-2 focus:ring-blue-600"
                      />
                    </label>
                    <label className="sm:col-span-3 block space-y-1">
                      <span className="text-[11px] font-medium text-slate-600">After Period</span>
                      <select
                        value={Math.min(brk.afterTeachingPeriod, Math.max(1, teachingPeriods - 1))}
                        onChange={(e) =>
                          updateBreak(brk.id, {
                            afterTeachingPeriod: parseInt(e.target.value, 10),
                          })
                        }
                        className="w-full px-2.5 py-1.5 text-xs font-mono bg-white border border-slate-200 rounded focus:outline-none focus:ring-2 focus:ring-blue-600"
                      >
                        {Array.from({ length: Math.max(1, teachingPeriods - 1) }, (_, idx) => idx + 1).map(
                          (num) => (
                            <option key={num} value={num}>
                              After P{num}
                            </option>
                          )
                        )}
                      </select>
                    </label>
                    <label className="sm:col-span-3 block space-y-1">
                      <span className="text-[11px] font-medium text-slate-600">Minutes</span>
                      <input
                        type="number"
                        min={10}
                        max={90}
                        step={5}
                        value={brk.durationMinutes}
                        onChange={(e) =>
                          updateBreak(brk.id, {
                            durationMinutes: Math.max(10, parseInt(e.target.value || "30", 10)),
                          })
                        }
                        className="w-full px-2.5 py-1.5 text-xs font-mono tabular-nums bg-white border border-slate-200 rounded focus:outline-none focus:ring-2 focus:ring-blue-600"
                      />
                    </label>
                    <div className="sm:col-span-1 flex justify-end">
                      <button
                        type="button"
                        onClick={() => removeBreak(brk.id)}
                        aria-label={`Remove ${brk.label}`}
                        className="p-1.5 text-slate-500 hover:text-rose-700 hover:bg-rose-50 rounded transition-colors"
                      >
                        <Trash2 className="w-4 h-4" />
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </section>

          <section className="bg-white border border-slate-200 rounded-lg p-5 space-y-4">
            <h2 className="text-sm font-semibold text-slate-900">
              Daily Workload & Solver Parameters
            </h2>
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
              <label className="block space-y-1">
                <span className="text-xs font-medium text-slate-700">Max Class Hours / Day</span>
                <input
                  type="number"
                  min={1}
                  max={teachingPeriods}
                  value={divisionMaxDaily}
                  onChange={(e) =>
                    setDivisionMaxDaily(Math.max(1, parseInt(e.target.value || "7", 10)))
                  }
                  className="w-full px-3 py-2 text-xs font-mono tabular-nums bg-white border border-slate-200 rounded-md focus:outline-none focus:ring-2 focus:ring-blue-600"
                />
              </label>

              <label className="block space-y-1">
                <span className="text-xs font-medium text-slate-700">Max Batch Labs / Day</span>
                <input
                  type="number"
                  min={1}
                  max={4}
                  value={maxDailyPracticals}
                  onChange={(e) =>
                    setMaxDailyPracticals(Math.max(1, parseInt(e.target.value || "1", 10)))
                  }
                  className="w-full px-3 py-2 text-xs font-mono tabular-nums bg-white border border-slate-200 rounded-md focus:outline-none focus:ring-2 focus:ring-blue-600"
                />
              </label>

              <label className="block space-y-1">
                <span className="text-xs font-medium text-slate-700">Solver Timeout (sec)</span>
                <input
                  type="number"
                  min={2}
                  max={120}
                  value={timeoutSeconds}
                  onChange={(e) =>
                    setTimeoutSeconds(Math.max(2, parseInt(e.target.value || "15", 10)))
                  }
                  className="w-full px-3 py-2 text-xs font-mono tabular-nums bg-white border border-slate-200 rounded-md focus:outline-none focus:ring-2 focus:ring-blue-600"
                />
              </label>
            </div>

            <label className="inline-flex items-center gap-2 text-xs text-slate-700 cursor-pointer">
              <input
                type="checkbox"
                checked={applyToAllDivisions}
                onChange={(e) => setApplyToAllDivisions(e.target.checked)}
                className="rounded border-slate-300 text-blue-700 focus:ring-blue-600"
              />
              <span>Update max daily hours across all divisions ({problem.classes.length})</span>
            </label>

            <div className="flex flex-wrap items-center justify-end gap-2.5 pt-2 border-t border-slate-200">
              <button
                type="button"
                disabled={isSolving}
                onClick={() =>
                  onSaveConfig(
                    buildNextConfig(),
                    applyToAllDivisions ? divisionMaxDaily : null,
                    false
                  )
                }
                className="px-4 py-2 text-xs font-medium text-slate-700 bg-white border border-slate-200 rounded-md hover:bg-slate-50 transition-colors whitespace-nowrap"
              >
                Save Settings Only
              </button>
              <button
                type="button"
                disabled={isSolving}
                onClick={() =>
                  onSaveConfig(
                    buildNextConfig(),
                    applyToAllDivisions ? divisionMaxDaily : null,
                    true
                  )
                }
                className="px-4 py-2 text-xs font-medium text-white bg-blue-700 rounded-md hover:bg-blue-800 disabled:opacity-50 transition-colors whitespace-nowrap"
              >
                {isSolving ? "Solving..." : "Save & Generate Timetable"}
              </button>
            </div>
          </section>
        </div>

        <aside className="lg:col-span-5">
          <div className="bg-white border border-slate-200 rounded-lg overflow-hidden">
            <div className="px-4 py-3 border-b border-slate-200 flex items-center justify-between">
              <h2 className="text-sm font-semibold text-slate-900">Daily Slot Preview</h2>
              <span className="text-xs text-slate-500 font-mono tabular-nums">
                {teachingPeriods} teach · {computedTimeline.labBlocksPerDay} lab blocks/day
              </span>
            </div>

            <table className="w-full text-xs text-left border-collapse">
              <thead className="bg-slate-50 border-b border-slate-200 text-slate-600">
                <tr>
                  <th className="px-3 py-2 font-medium">Slot</th>
                  <th className="px-3 py-2 font-medium">Type</th>
                  <th className="px-3 py-2 font-medium">Clock Interval</th>
                </tr>
              </thead>
              <tbody>
                {computedTimeline.slots.map((slot) => (
                  <tr
                    key={slot.index}
                    className={`border-b last:border-b-0 border-slate-100 ${
                      slot.isBreak ? "bg-amber-50/60" : ""
                    }`}
                  >
                    <td className="px-3 py-2 font-mono text-slate-600">
                      {slot.isBreak ? "BRK" : `P${slot.teachingNumber}`}
                    </td>
                    <td className="px-3 py-2 font-medium text-slate-900">
                      {slot.isBreak ? slot.label : "Teaching"}
                    </td>
                    <td className="px-3 py-2 font-mono tabular-nums text-slate-700">
                      {slot.timeRange}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </aside>
      </div>
    </div>
  );
}
