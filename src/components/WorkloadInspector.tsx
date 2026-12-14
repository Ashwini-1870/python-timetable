import { Fragment, useMemo, useState } from "react";
import { CalendarX2, Play, Plus, Trash2 } from "lucide-react";
import type {
  Batch,
  ClassDivision,
  Room,
  RoomType,
  ScheduleConfig,
  ScheduledSession,
  SessionType,
  Subject,
  Teacher,
  TeachingLoadEntry,
  TimeSlot,
  TimetableProblem,
} from "../types/timetable";

interface WorkloadInspectorProps {
  problem: TimetableProblem;
  sessions: ScheduledSession[];
  isSolving: boolean;
  onUpdateProblem: (nextProblem: TimetableProblem, notice: string, andSolve?: boolean) => void;
}

type EditorSection = "loads" | "faculty" | "rooms" | "divisions" | "subjects";

function BlockedSlotEditor({
  config,
  blockedSlots,
  onChange,
}: {
  config: ScheduleConfig;
  blockedSlots: TimeSlot[];
  onChange: (next: TimeSlot[]) => void;
}) {
  const breakSet = new Set(config.break_periods);
  const keySet = new Set(blockedSlots.map((s) => `${s.day}:${s.period}`));

  function toggle(day: number, period: number) {
    const k = `${day}:${period}`;
    if (keySet.has(k)) {
      onChange(blockedSlots.filter((s) => !(s.day === day && s.period === period)));
    } else {
      onChange([...blockedSlots, { day, period }]);
    }
  }

  return (
    <div className="p-3 bg-slate-50 border border-slate-200 rounded-md space-y-2">
      <div className="text-[11px] font-medium text-slate-700">
        Blocked / Unavailable Slots (click periods to toggle unavailability)
      </div>
      <div className="overflow-x-auto">
        <table className="text-[11px] border-collapse">
          <thead>
            <tr>
              <th className="pr-3 py-1 text-left font-medium text-slate-500">Day</th>
              {Array.from({ length: config.periods_per_day }, (_, p) => (
                <th key={p} className="px-1.5 py-1 font-mono font-medium text-slate-600">
                  {breakSet.has(p) ? "BRK" : `P${p + 1}`}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {config.days.map((dayName, d) => (
              <tr key={dayName}>
                <td className="pr-3 py-1 font-medium text-slate-700">{dayName.slice(0, 3)}</td>
                {Array.from({ length: config.periods_per_day }, (_, p) => {
                  const isBreak = breakSet.has(p);
                  const blocked = keySet.has(`${d}:${p}`);
                  return (
                    <td key={p} className="p-0.5">
                      <button
                        type="button"
                        disabled={isBreak}
                        onClick={() => toggle(d, p)}
                        className={`w-7 h-6 rounded text-[10px] font-mono border transition-colors ${
                          isBreak
                            ? "bg-amber-50 border-amber-200 text-amber-500 cursor-not-allowed"
                            : blocked
                              ? "bg-rose-600 border-rose-700 text-white"
                              : "bg-white border-slate-200 text-slate-600 hover:bg-slate-100"
                        }`}
                      >
                        {isBreak ? "—" : blocked ? "X" : "OK"}
                      </button>
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

export function WorkloadInspector({
  problem,
  sessions,
  isSolving,
  onUpdateProblem,
}: WorkloadInspectorProps) {
  const [section, setSection] = useState<EditorSection>("loads");
  const [search, setSearch] = useState<string>("");
  const [classFilter, setClassFilter] = useState<string>("ALL");
  const [expandedBlockKey, setExpandedBlockKey] = useState<string | null>(null);

  // New Teaching Load draft
  const [newLoadClass, setNewLoadClass] = useState<string>(problem.classes[0]?.id ?? "");
  const [newLoadSubjCode, setNewLoadSubjCode] = useState<string>(problem.subjects[0]?.code ?? "");
  const [newLoadSubjName, setNewLoadSubjName] = useState<string>(problem.subjects[0]?.name ?? "");
  const [newLoadType, setNewLoadType] = useState<SessionType>("LECTURE");
  const [newLoadHours, setNewLoadHours] = useState<number>(3);
  const [newLoadTeacher, setNewLoadTeacher] = useState<string>(problem.teachers[0]?.id ?? "");
  const [newLoadBatch, setNewLoadBatch] = useState<string>("");
  const [newLoadTags, setNewLoadTags] = useState<string>("");
  const [newLoadFixed, setNewLoadFixed] = useState<boolean>(false);
  const [newLoadFixedDay, setNewLoadFixedDay] = useState<number>(0);
  const [newLoadFixedPeriod, setNewLoadFixedPeriod] = useState<number>(0);
  const [newLoadFixedRoom, setNewLoadFixedRoom] = useState<string>("");

  const activeNewLoadClass = problem.classes.some((c) => c.id === newLoadClass)
    ? newLoadClass
    : (problem.classes[0]?.id ?? "");
  const activeNewLoadTeacher = problem.teachers.some((t) => t.id === newLoadTeacher)
    ? newLoadTeacher
    : (problem.teachers[0]?.id ?? "");
  const activeNewLoadFixedRoom = problem.rooms.some((r) => r.id === newLoadFixedRoom)
    ? newLoadFixedRoom
    : "";

  // New Faculty draft
  const [newTeacherId, setNewTeacherId] = useState<string>("");
  const [newTeacherName, setNewTeacherName] = useState<string>("");
  const [newTeacherMaxDay, setNewTeacherMaxDay] = useState<number>(5);
  const [newTeacherMaxWeek, setNewTeacherMaxWeek] = useState<number>(20);

  // New Room draft
  const [newRoomId, setNewRoomId] = useState<string>("");
  const [newRoomName, setNewRoomName] = useState<string>("");
  const [newRoomType, setNewRoomType] = useState<RoomType>("CLASSROOM");
  const [newRoomCap, setNewRoomCap] = useState<number>(75);
  const [newRoomTags, setNewRoomTags] = useState<string>("");

  // New Division & Batch drafts
  const [newClassId, setNewClassId] = useState<string>("");
  const [newClassName, setNewClassName] = useState<string>("");
  const [newClassStrength, setNewClassStrength] = useState<number>(60);
  const [newClassMaxDay, setNewClassMaxDay] = useState<number>(7);
  const [newBatchClassId, setNewBatchClassId] = useState<string>(problem.classes[0]?.id ?? "");
  const activeNewBatchClassId = problem.classes.some((c) => c.id === newBatchClassId)
    ? newBatchClassId
    : (problem.classes[0]?.id ?? "");
  const [newBatchId, setNewBatchId] = useState<string>("");
  const [newBatchStrength, setNewBatchStrength] = useState<number>(20);

  // New Subject draft
  const [newSubjCode, setNewSubjCode] = useState<string>("");
  const [newSubjName, setNewSubjName] = useState<string>("");
  const [newSubjMaxDaily, setNewSubjMaxDaily] = useState<number>(1);

  const teacherAssignedHours = useMemo(() => {
    const map = new Map<string, number>();
    for (const s of sessions) {
      map.set(s.teacher_id, (map.get(s.teacher_id) ?? 0) + s.duration);
    }
    return map;
  }, [sessions]);

  const roomAssignedHours = useMemo(() => {
    const map = new Map<string, number>();
    for (const s of sessions) {
      map.set(s.room_id, (map.get(s.room_id) ?? 0) + s.duration);
    }
    return map;
  }, [sessions]);

  const filteredLoads = useMemo(() => {
    const q = search.trim().toLowerCase();
    return problem.teaching_loads.filter((load) => {
      if (classFilter !== "ALL" && load.class_id !== classFilter) return false;
      if (!q) return true;
      return (
        load.class_id.toLowerCase().includes(q) ||
        load.subject_code.toLowerCase().includes(q) ||
        (load.subject_name ?? "").toLowerCase().includes(q) ||
        load.teacher_id.toLowerCase().includes(q) ||
        (load.batch_id ?? "").toLowerCase().includes(q)
      );
    });
  }, [problem.teaching_loads, search, classFilter]);

  function handleAddLoad() {
    const clsId = activeNewLoadClass;
    const tId = activeNewLoadTeacher;
    const scode = newLoadSubjCode.trim().toUpperCase();
    if (!clsId || !tId || !scode) return;

    const existingSubj = problem.subjects.find((s) => s.code === scode);
    const sname = newLoadSubjName.trim() || existingSubj?.name || scode;
    const nextSubjects = existingSubj
      ? problem.subjects
      : [...problem.subjects, { code: scode, name: sname, max_daily_lectures: 1 }];

    const hrs =
      newLoadType === "PRACTICAL"
        ? Math.max(2, newLoadHours % 2 === 0 ? newLoadHours : newLoadHours + 1)
        : Math.max(1, newLoadHours);

    let nextBatches = problem.batches;
    const divBatches = problem.batches.filter((b) => b.class_id === clsId);
    let resolvedBatch: string | null = null;
    if (newLoadType === "PRACTICAL") {
      const validDraftBatch = divBatches.some((b) => b.id === newLoadBatch) ? newLoadBatch : "";
      if (validDraftBatch) {
        resolvedBatch = validDraftBatch;
      } else if (divBatches[0]) {
        resolvedBatch = divBatches[0].id;
      } else {
        const autoBatchId = `${clsId}-B1`;
        nextBatches = [...problem.batches, { id: autoBatchId, name: autoBatchId, class_id: clsId, strength: 20 }];
        resolvedBatch = autoBatchId;
      }
    }

    const tags = newLoadTags
      .split(",")
      .map((x) => x.trim().toLowerCase())
      .filter(Boolean);

    const newEntry: TeachingLoadEntry = {
      id: `L-${Date.now().toString().slice(-5)}`,
      class_id: clsId,
      subject_code: scode,
      subject_name: sname,
      session_type: newLoadType,
      weekly_hours: hrs,
      teacher_id: tId,
      candidate_teacher_ids: [tId],
      batch_id: resolvedBatch,
      required_room_tags: tags,
      is_fixed: newLoadFixed,
      fixed_slot: newLoadFixed
        ? {
            day: Math.min(newLoadFixedDay, Math.max(0, problem.config.days.length - 1)),
            start_period: Math.min(newLoadFixedPeriod, Math.max(0, problem.config.periods_per_day - 1)),
            room_id: activeNewLoadFixedRoom || null,
            teacher_id: tId,
          }
        : null,
    };

    onUpdateProblem(
      {
        ...problem,
        batches: nextBatches,
        subjects: nextSubjects,
        teaching_loads: [...problem.teaching_loads, newEntry],
      },
      `Added ${newEntry.session_type.toLowerCase()} load ${scode} (${hrs}h) for ${clsId}.`
    );
    setNewLoadTags("");
  }

  function updateLoadRow(loadId: string, patch: Partial<TeachingLoadEntry>) {
    let nextBatches = problem.batches;
    const nextLoads = problem.teaching_loads.map((l) => {
      if (l.id !== loadId) return l;
      const merged = { ...l, ...patch };
      if (patch.teacher_id) {
        merged.candidate_teacher_ids = [patch.teacher_id];
        if (merged.fixed_slot) {
          merged.fixed_slot = { ...merged.fixed_slot, teacher_id: patch.teacher_id };
        }
      }
      if (merged.session_type === "LECTURE") {
        merged.batch_id = null;
      } else {
        const targetDivBatches = nextBatches.filter((b) => b.class_id === merged.class_id);
        const batchValid = targetDivBatches.some((b) => b.id === merged.batch_id);
        if (!batchValid) {
          if (targetDivBatches[0]) {
            merged.batch_id = targetDivBatches[0].id;
          } else {
            const autoBatchId = `${merged.class_id}-B1`;
            nextBatches = [
              ...nextBatches,
              { id: autoBatchId, name: autoBatchId, class_id: merged.class_id, strength: 20 },
            ];
            merged.batch_id = autoBatchId;
          }
        }
        if (merged.weekly_hours % 2 !== 0) {
          merged.weekly_hours = Math.max(2, merged.weekly_hours + 1);
        }
      }
      return merged;
    });

    onUpdateProblem(
      {
        ...problem,
        batches: nextBatches,
        teaching_loads: nextLoads,
      },
      `Updated load entry ${loadId}.`
    );
  }

  function deleteLoadRow(loadId: string) {
    onUpdateProblem(
      {
        ...problem,
        teaching_loads: problem.teaching_loads.filter((l) => l.id !== loadId),
      },
      `Removed load entry ${loadId}.`
    );
  }

  function handleAddTeacher() {
    const id = (newTeacherId.trim() || `T${problem.teachers.length + 1}`).toUpperCase();
    const name = newTeacherName.trim() || id;
    if (problem.teachers.some((t) => t.id === id)) return;
    const next: Teacher = {
      id,
      name,
      short_code: id.slice(0, 4),
      max_daily_hours: Math.max(1, newTeacherMaxDay),
      max_weekly_hours: Math.max(1, newTeacherMaxWeek),
      blocked_slots: [],
    };
    onUpdateProblem(
      { ...problem, teachers: [...problem.teachers, next] },
      `Added faculty member ${name} (${id}).`
    );
    setNewTeacherId("");
    setNewTeacherName("");
  }

  function updateTeacher(id: string, patch: Partial<Teacher>) {
    onUpdateProblem(
      {
        ...problem,
        teachers: problem.teachers.map((t) => (t.id === id ? { ...t, ...patch } : t)),
      },
      `Updated faculty ${id}.`
    );
  }

  function deleteTeacher(id: string) {
    const remainingTeachers = problem.teachers.filter((t) => t.id !== id);
    const cleanedLoads = problem.teaching_loads.filter((l) => l.teacher_id !== id);
    onUpdateProblem(
      {
        ...problem,
        teachers: remainingTeachers,
        teaching_loads: cleanedLoads,
      },
      `Removed faculty ${id} and their assigned loads.`
    );
  }

  function handleAddRoom() {
    const id = (newRoomId.trim() || `R-${problem.rooms.length + 1}`).toUpperCase();
    const name = newRoomName.trim() || id;
    if (problem.rooms.some((r) => r.id === id)) return;
    const tags = newRoomTags
      .split(",")
      .map((x) => x.trim().toLowerCase())
      .filter(Boolean);
    const next: Room = {
      id,
      name,
      room_type: newRoomType,
      capacity: Math.max(10, newRoomCap),
      tags,
      blocked_slots: [],
    };
    onUpdateProblem(
      { ...problem, rooms: [...problem.rooms, next] },
      `Added ${newRoomType.toLowerCase()} ${id}.`
    );
    setNewRoomId("");
    setNewRoomName("");
    setNewRoomTags("");
  }

  function updateRoom(id: string, patch: Partial<Room>) {
    onUpdateProblem(
      {
        ...problem,
        rooms: problem.rooms.map((r) => (r.id === id ? { ...r, ...patch } : r)),
      },
      `Updated room ${id}.`
    );
  }

  function deleteRoom(id: string) {
    onUpdateProblem(
      {
        ...problem,
        rooms: problem.rooms.filter((r) => r.id !== id),
        teaching_loads: problem.teaching_loads.map((l) =>
          l.fixed_slot?.room_id === id
            ? { ...l, fixed_slot: { ...l.fixed_slot, room_id: null } }
            : l
        ),
      },
      `Removed room ${id}.`
    );
  }

  function handleAddDivision() {
    const id = newClassId.trim();
    if (!id || problem.classes.some((c) => c.id === id)) return;
    const next: ClassDivision = {
      id,
      name: newClassName.trim() || id,
      year_group: id.split("-")[0] || id,
      strength: Math.max(10, newClassStrength),
      max_daily_hours: Math.max(1, newClassMaxDay),
      blocked_slots: [],
    };
    onUpdateProblem(
      { ...problem, classes: [...problem.classes, next] },
      `Added division ${id}.`
    );
    setNewClassId("");
    setNewClassName("");
  }

  function updateDivision(id: string, patch: Partial<ClassDivision>) {
    onUpdateProblem(
      {
        ...problem,
        classes: problem.classes.map((c) => (c.id === id ? { ...c, ...patch } : c)),
      },
      `Updated division ${id}.`
    );
  }

  function deleteDivision(id: string) {
    onUpdateProblem(
      {
        ...problem,
        classes: problem.classes.filter((c) => c.id !== id),
        batches: problem.batches.filter((b) => b.class_id !== id),
        teaching_loads: problem.teaching_loads.filter((l) => l.class_id !== id),
      },
      `Removed division ${id} and its associated batches/loads.`
    );
  }

  function handleAddBatch() {
    const cid = activeNewBatchClassId;
    const bid = newBatchId.trim();
    if (!cid || !bid || problem.batches.some((b) => b.id === bid)) return;
    const next: Batch = {
      id: bid,
      name: bid,
      class_id: cid,
      strength: Math.max(5, newBatchStrength),
    };
    onUpdateProblem(
      { ...problem, batches: [...problem.batches, next] },
      `Added batch ${bid} to ${cid}.`
    );
    setNewBatchId("");
  }

  function handleAddSubject() {
    const code = newSubjCode.trim().toUpperCase();
    if (!code || problem.subjects.some((s) => s.code === code)) return;
    const next: Subject = {
      code,
      name: newSubjName.trim() || code,
      max_daily_lectures: Math.max(1, newSubjMaxDaily),
    };
    onUpdateProblem(
      { ...problem, subjects: [...problem.subjects, next] },
      `Added subject ${code}.`
    );
    setNewSubjCode("");
    setNewSubjName("");
  }

  const subTabs: Array<{ id: EditorSection; label: string; count: number }> = [
    { id: "loads", label: "Teaching Loads", count: problem.teaching_loads.length },
    { id: "faculty", label: "Faculty & Availability", count: problem.teachers.length },
    { id: "rooms", label: "Rooms & Labs", count: problem.rooms.length },
    { id: "divisions", label: "Divisions & Batches", count: problem.classes.length },
    { id: "subjects", label: "Subjects", count: problem.subjects.length },
  ];

  return (
    <div className="space-y-5">
      <div className="bg-white border border-slate-200 rounded-lg px-4 py-3 flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-1 p-1 bg-slate-100 rounded-md">
          {subTabs.map((tab) => (
            <button
              key={tab.id}
              type="button"
              onClick={() => setSection(tab.id)}
              className={`px-3 py-1.5 text-xs font-medium rounded transition-colors whitespace-nowrap ${
                section === tab.id
                  ? "bg-white text-slate-900 shadow-xs"
                  : "text-slate-600 hover:text-slate-900"
              }`}
            >
              {tab.label} ({tab.count})
            </button>
          ))}
        </div>

        <button
          type="button"
          disabled={isSolving}
          onClick={() =>
            onUpdateProblem(problem, "Re-generating timetable with updated admin data...", true)
          }
          className="inline-flex items-center gap-1.5 px-4 py-2 text-xs font-medium text-white bg-blue-700 hover:bg-blue-800 disabled:opacity-50 rounded-md transition-colors whitespace-nowrap"
        >
          <Play className="w-3.5 h-3.5" />
          {isSolving ? "Solving..." : "Generate Timetable with Changes"}
        </button>
      </div>

      {section === "loads" && (
        <div className="space-y-5">
          <section className="bg-white border border-slate-200 rounded-lg p-4 space-y-3">
            <h3 className="text-xs font-semibold text-slate-900 uppercase tracking-wide">
              Add Teaching Load Entry
            </h3>
            <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-8 gap-2.5 items-end">
              <label className="block space-y-1">
                <span className="text-[11px] font-medium text-slate-600">Division</span>
                <select
                  value={activeNewLoadClass}
                  onChange={(e) => setNewLoadClass(e.target.value)}
                  className="w-full px-2 py-1.5 text-xs bg-white border border-slate-200 rounded"
                >
                  {problem.classes.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.id}
                    </option>
                  ))}
                </select>
              </label>

              <label className="block space-y-1">
                <span className="text-[11px] font-medium text-slate-600">Subject Code</span>
                <input
                  type="text"
                  value={newLoadSubjCode}
                  onChange={(e) => setNewLoadSubjCode(e.target.value)}
                  placeholder="DS201"
                  className="w-full px-2 py-1.5 text-xs font-mono bg-white border border-slate-200 rounded"
                />
              </label>

              <label className="block space-y-1">
                <span className="text-[11px] font-medium text-slate-600">Subject Name</span>
                <input
                  type="text"
                  value={newLoadSubjName}
                  onChange={(e) => setNewLoadSubjName(e.target.value)}
                  placeholder="Algorithms"
                  className="w-full px-2 py-1.5 text-xs bg-white border border-slate-200 rounded"
                />
              </label>

              <label className="block space-y-1">
                <span className="text-[11px] font-medium text-slate-600">Type</span>
                <select
                  value={newLoadType}
                  onChange={(e) => setNewLoadType(e.target.value as SessionType)}
                  className="w-full px-2 py-1.5 text-xs bg-white border border-slate-200 rounded"
                >
                  <option value="LECTURE">LECTURE</option>
                  <option value="PRACTICAL">PRACTICAL</option>
                </select>
              </label>

              <label className="block space-y-1">
                <span className="text-[11px] font-medium text-slate-600">Hrs / Wk</span>
                <input
                  type="number"
                  min={1}
                  max={12}
                  value={newLoadHours}
                  onChange={(e) => setNewLoadHours(Math.max(1, parseInt(e.target.value || "1", 10)))}
                  className="w-full px-2 py-1.5 text-xs font-mono tabular-nums bg-white border border-slate-200 rounded"
                />
              </label>

              <label className="block space-y-1">
                <span className="text-[11px] font-medium text-slate-600">Faculty</span>
                <select
                  value={activeNewLoadTeacher}
                  onChange={(e) => setNewLoadTeacher(e.target.value)}
                  className="w-full px-2 py-1.5 text-xs bg-white border border-slate-200 rounded"
                >
                  {problem.teachers.map((t) => (
                    <option key={t.id} value={t.id}>
                      {t.id} · {t.name}
                    </option>
                  ))}
                </select>
              </label>

              {newLoadType === "PRACTICAL" ? (
                <label className="block space-y-1">
                  <span className="text-[11px] font-medium text-slate-600">Batch</span>
                  <select
                    value={newLoadBatch}
                    onChange={(e) => setNewLoadBatch(e.target.value)}
                    className="w-full px-2 py-1.5 text-xs bg-white border border-slate-200 rounded"
                  >
                    <option value="">First Batch</option>
                    {problem.batches
                      .filter((b) => b.class_id === activeNewLoadClass)
                      .map((b) => (
                        <option key={b.id} value={b.id}>
                          {b.id}
                        </option>
                      ))}
                  </select>
                </label>
              ) : (
                <label className="block space-y-1">
                  <span className="text-[11px] font-medium text-slate-600">Room Tags</span>
                  <input
                    type="text"
                    value={newLoadTags}
                    onChange={(e) => setNewLoadTags(e.target.value)}
                    placeholder="optional"
                    className="w-full px-2 py-1.5 text-xs bg-white border border-slate-200 rounded"
                  />
                </label>
              )}

              <button
                type="button"
                onClick={handleAddLoad}
                className="inline-flex items-center justify-center gap-1 px-3 py-1.5 text-xs font-medium text-white bg-slate-900 hover:bg-slate-800 rounded h-[30px]"
              >
                <Plus className="w-3.5 h-3.5" />
                Add Load
              </button>
            </div>

            <div className="flex flex-wrap items-center gap-4 pt-1 text-xs text-slate-700">
              <label className="inline-flex items-center gap-1.5 cursor-pointer">
                <input
                  type="checkbox"
                  checked={newLoadFixed}
                  onChange={(e) => setNewLoadFixed(e.target.checked)}
                  className="rounded border-slate-300 text-blue-700"
                />
                <span>Pin to Fixed Slot</span>
              </label>
              {newLoadFixed && (
                <div className="flex flex-wrap items-center gap-2">
                  <select
                    value={newLoadFixedDay}
                    onChange={(e) => setNewLoadFixedDay(parseInt(e.target.value, 10))}
                    className="px-2 py-1 text-xs border border-slate-200 rounded"
                  >
                    {problem.config.days.map((d, idx) => (
                      <option key={d} value={idx}>
                        {d}
                      </option>
                    ))}
                  </select>
                  <select
                    value={newLoadFixedPeriod}
                    onChange={(e) => setNewLoadFixedPeriod(parseInt(e.target.value, 10))}
                    className="px-2 py-1 text-xs font-mono border border-slate-200 rounded"
                  >
                    {Array.from({ length: problem.config.periods_per_day }, (_, p) => (
                      <option key={p} value={p}>
                        P{p + 1} ({problem.config.period_labels[p] ?? ""})
                      </option>
                    ))}
                  </select>
                  <select
                    value={activeNewLoadFixedRoom}
                    onChange={(e) => setNewLoadFixedRoom(e.target.value)}
                    className="px-2 py-1 text-xs font-mono border border-slate-200 rounded"
                  >
                    <option value="">Any Eligible Room</option>
                    {problem.rooms.map((r) => (
                      <option key={r.id} value={r.id}>
                        {r.id}
                      </option>
                    ))}
                  </select>
                </div>
              )}
            </div>
          </section>

          <section className="bg-white border border-slate-200 rounded-lg overflow-hidden">
            <div className="px-4 py-3 border-b border-slate-200 flex flex-wrap items-center justify-between gap-3">
              <h2 className="text-sm font-semibold text-slate-900">
                Teaching Load Entries ({filteredLoads.length})
              </h2>
              <div className="flex flex-wrap items-center gap-2">
                <input
                  type="search"
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                  placeholder="Filter subject, teacher, batch..."
                  className="px-3 py-1.5 text-xs bg-white border border-slate-200 rounded-md focus:outline-none focus:ring-2 focus:ring-blue-600"
                />
                <select
                  value={classFilter}
                  onChange={(e) => setClassFilter(e.target.value)}
                  aria-label="Filter by division"
                  className="px-3 py-1.5 text-xs bg-white border border-slate-200 rounded-md focus:outline-none focus:ring-2 focus:ring-blue-600"
                >
                  <option value="ALL">All Divisions</option>
                  {problem.classes.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.id}
                    </option>
                  ))}
                </select>
              </div>
            </div>

            <div className="overflow-x-auto">
              <table className="w-full text-xs text-left border-collapse">
                <thead className="bg-slate-50 border-b border-slate-200 text-slate-600">
                  <tr>
                    <th className="px-3 py-2 font-medium">Division</th>
                    <th className="px-3 py-2 font-medium">Subject</th>
                    <th className="px-3 py-2 font-medium">Type</th>
                    <th className="px-3 py-2 font-medium">Hrs/Wk</th>
                    <th className="px-3 py-2 font-medium">Faculty</th>
                    <th className="px-3 py-2 font-medium">Batch</th>
                    <th className="px-3 py-2 font-medium">Room Tags / Fixed</th>
                    <th className="px-3 py-2 font-medium text-right">Remove</th>
                  </tr>
                </thead>
                <tbody>
                  {filteredLoads.map((l) => {
                    const divBatches = problem.batches.filter((b) => b.class_id === l.class_id);
                    return (
                      <tr key={l.id} className="border-b last:border-b-0 border-slate-100 hover:bg-slate-50/70">
                        <td className="px-3 py-2">
                          <select
                            value={l.class_id}
                            onChange={(e) => updateLoadRow(l.id, { class_id: e.target.value })}
                            className="px-2 py-1 text-xs font-mono bg-white border border-slate-200 rounded"
                          >
                            {problem.classes.map((c) => (
                              <option key={c.id} value={c.id}>
                                {c.id}
                              </option>
                            ))}
                          </select>
                        </td>
                        <td className="px-3 py-2">
                          <span className="font-mono font-medium">{l.subject_code}</span>{" "}
                          <span className="text-slate-600">{l.subject_name}</span>
                        </td>
                        <td className="px-3 py-2">
                          <select
                            value={l.session_type}
                            onChange={(e) =>
                              updateLoadRow(l.id, { session_type: e.target.value as SessionType })
                            }
                            className="px-2 py-1 text-xs bg-white border border-slate-200 rounded"
                          >
                            <option value="LECTURE">LECTURE</option>
                            <option value="PRACTICAL">PRACTICAL</option>
                          </select>
                        </td>
                        <td className="px-3 py-2">
                          <input
                            type="number"
                            min={1}
                            max={12}
                            step={l.session_type === "PRACTICAL" ? 2 : 1}
                            value={l.weekly_hours}
                            onChange={(e) =>
                              updateLoadRow(l.id, {
                                weekly_hours: Math.max(1, parseInt(e.target.value || "1", 10)),
                              })
                            }
                            className="w-14 px-2 py-1 text-xs font-mono tabular-nums bg-white border border-slate-200 rounded"
                          />
                        </td>
                        <td className="px-3 py-2">
                          <select
                            value={l.teacher_id}
                            onChange={(e) => updateLoadRow(l.id, { teacher_id: e.target.value })}
                            className="px-2 py-1 text-xs font-mono bg-white border border-slate-200 rounded max-w-[170px]"
                          >
                            {problem.teachers.map((t) => (
                              <option key={t.id} value={t.id}>
                                {t.id} · {t.name}
                              </option>
                            ))}
                          </select>
                        </td>
                        <td className="px-3 py-2">
                          {l.session_type === "PRACTICAL" ? (
                            <select
                              value={l.batch_id ?? ""}
                              onChange={(e) =>
                                updateLoadRow(l.id, { batch_id: e.target.value || null })
                              }
                              className="px-2 py-1 text-xs font-mono bg-white border border-slate-200 rounded"
                            >
                              {divBatches.map((b) => (
                                <option key={b.id} value={b.id}>
                                  {b.id}
                                </option>
                              ))}
                            </select>
                          ) : (
                            <span className="text-slate-400">All</span>
                          )}
                        </td>
                        <td className="px-3 py-2 text-slate-600">
                          {l.fixed_slot
                            ? `Fixed ${problem.config.days[l.fixed_slot.day]?.slice(0, 3) ?? "D"} P${l.fixed_slot.start_period + 1}${l.fixed_slot.room_id ? ` · ${l.fixed_slot.room_id}` : ""}`
                            : (
                              <input
                                type="text"
                                value={l.required_room_tags.join(", ")}
                                onChange={(e) =>
                                  updateLoadRow(l.id, {
                                    required_room_tags: e.target.value
                                      .split(",")
                                      .map((x) => x.trim().toLowerCase())
                                      .filter(Boolean),
                                  })
                                }
                                placeholder="Standard"
                                className="w-28 px-2 py-1 text-xs font-mono bg-white border border-slate-200 rounded"
                              />
                            )}
                        </td>
                        <td className="px-3 py-2 text-right">
                          <button
                            type="button"
                            onClick={() => deleteLoadRow(l.id)}
                            aria-label={`Delete load ${l.id}`}
                            className="p-1 text-slate-400 hover:text-rose-700 rounded"
                          >
                            <Trash2 className="w-3.5 h-3.5" />
                          </button>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </section>
        </div>
      )}

      {section === "faculty" && (
        <div className="space-y-5">
          <section className="bg-white border border-slate-200 rounded-lg p-4 space-y-3">
            <h3 className="text-xs font-semibold text-slate-900 uppercase tracking-wide">
              Add Faculty Member
            </h3>
            <div className="grid grid-cols-2 sm:grid-cols-5 gap-2.5 items-end">
              <label className="block space-y-1">
                <span className="text-[11px] font-medium text-slate-600">Faculty ID</span>
                <input
                  type="text"
                  value={newTeacherId}
                  onChange={(e) => setNewTeacherId(e.target.value)}
                  placeholder="T15"
                  className="w-full px-2.5 py-1.5 text-xs font-mono border border-slate-200 rounded"
                />
              </label>
              <label className="block space-y-1 sm:col-span-2">
                <span className="text-[11px] font-medium text-slate-600">Full Name</span>
                <input
                  type="text"
                  value={newTeacherName}
                  onChange={(e) => setNewTeacherName(e.target.value)}
                  placeholder="Prof. Name"
                  className="w-full px-2.5 py-1.5 text-xs border border-slate-200 rounded"
                />
              </label>
              <label className="block space-y-1">
                <span className="text-[11px] font-medium text-slate-600">Max/Day · Max/Wk</span>
                <div className="flex gap-1.5">
                  <input
                    type="number"
                    min={1}
                    max={10}
                    value={newTeacherMaxDay}
                    onChange={(e) => setNewTeacherMaxDay(parseInt(e.target.value || "5", 10))}
                    className="w-1/2 px-2 py-1.5 text-xs font-mono border border-slate-200 rounded"
                  />
                  <input
                    type="number"
                    min={1}
                    max={40}
                    value={newTeacherMaxWeek}
                    onChange={(e) => setNewTeacherMaxWeek(parseInt(e.target.value || "20", 10))}
                    className="w-1/2 px-2 py-1.5 text-xs font-mono border border-slate-200 rounded"
                  />
                </div>
              </label>
              <button
                type="button"
                onClick={handleAddTeacher}
                className="inline-flex items-center justify-center gap-1 px-3 py-1.5 text-xs font-medium text-white bg-slate-900 hover:bg-slate-800 rounded h-[30px]"
              >
                <Plus className="w-3.5 h-3.5" />
                Add Faculty
              </button>
            </div>
          </section>

          <section className="bg-white border border-slate-200 rounded-lg overflow-hidden">
            <table className="w-full text-xs text-left border-collapse">
              <thead className="bg-slate-50 border-b border-slate-200 text-slate-600">
                <tr>
                  <th className="px-3 py-2 font-medium">ID</th>
                  <th className="px-3 py-2 font-medium">Name</th>
                  <th className="px-3 py-2 font-medium text-right">Assigned</th>
                  <th className="px-3 py-2 font-medium">Max / Day</th>
                  <th className="px-3 py-2 font-medium">Max / Wk</th>
                  <th className="px-3 py-2 font-medium">Blocked Slots</th>
                  <th className="px-3 py-2 font-medium text-right">Remove</th>
                </tr>
              </thead>
              <tbody>
                {problem.teachers.map((t) => {
                  const planned = problem.teaching_loads
                    .filter((l) => l.teacher_id === t.id)
                    .reduce((acc, l) => acc + l.weekly_hours, 0);
                  const actual = teacherAssignedHours.get(t.id) ?? planned;
                  const blockKey = `t:${t.id}`;
                  const isOpen = expandedBlockKey === blockKey;
                  return (
                    <Fragment key={t.id}>
                      <tr className="border-b border-slate-100">
                        <td className="px-3 py-2 font-mono font-medium text-slate-800">{t.id}</td>
                        <td className="px-3 py-2">
                          <input
                            type="text"
                            value={t.name}
                            onChange={(e) => updateTeacher(t.id, { name: e.target.value })}
                            className="w-full px-2 py-1 text-xs border border-slate-200 rounded"
                          />
                        </td>
                        <td className="px-3 py-2 text-right font-mono tabular-nums text-slate-800">
                          {actual}h
                        </td>
                        <td className="px-3 py-2">
                          <input
                            type="number"
                            min={1}
                            max={12}
                            value={t.max_daily_hours}
                            onChange={(e) =>
                              updateTeacher(t.id, {
                                max_daily_hours: Math.max(1, parseInt(e.target.value || "1", 10)),
                              })
                            }
                            className="w-16 px-2 py-1 text-xs font-mono tabular-nums border border-slate-200 rounded"
                          />
                        </td>
                        <td className="px-3 py-2">
                          <input
                            type="number"
                            min={1}
                            max={48}
                            value={t.max_weekly_hours}
                            onChange={(e) =>
                              updateTeacher(t.id, {
                                max_weekly_hours: Math.max(1, parseInt(e.target.value || "1", 10)),
                              })
                            }
                            className="w-16 px-2 py-1 text-xs font-mono tabular-nums border border-slate-200 rounded"
                          />
                        </td>
                        <td className="px-3 py-2">
                          <button
                            type="button"
                            onClick={() => setExpandedBlockKey(isOpen ? null : blockKey)}
                            className="inline-flex items-center gap-1 px-2 py-1 text-xs border border-slate-200 rounded hover:bg-slate-50 font-mono"
                          >
                            <CalendarX2 className="w-3 h-3" />
                            {t.blocked_slots.length} blocked
                          </button>
                        </td>
                        <td className="px-3 py-2 text-right">
                          <button
                            type="button"
                            onClick={() => deleteTeacher(t.id)}
                            aria-label={`Delete faculty ${t.id}`}
                            className="p-1 text-slate-400 hover:text-rose-700"
                          >
                            <Trash2 className="w-3.5 h-3.5" />
                          </button>
                        </td>
                      </tr>
                      {isOpen && (
                        <tr key={`${t.id}-blk`} className="border-b border-slate-200">
                          <td colSpan={7} className="p-3">
                            <BlockedSlotEditor
                              config={problem.config}
                              blockedSlots={t.blocked_slots}
                              onChange={(nextSlots) =>
                                updateTeacher(t.id, { blocked_slots: nextSlots })
                              }
                            />
                          </td>
                        </tr>
                      )}
                    </Fragment>
                  );
                })}
              </tbody>
            </table>
          </section>
        </div>
      )}

      {section === "rooms" && (
        <div className="space-y-5">
          <section className="bg-white border border-slate-200 rounded-lg p-4 space-y-3">
            <h3 className="text-xs font-semibold text-slate-900 uppercase tracking-wide">
              Add Classroom or Laboratory
            </h3>
            <div className="grid grid-cols-2 sm:grid-cols-6 gap-2.5 items-end">
              <label className="block space-y-1">
                <span className="text-[11px] font-medium text-slate-600">Room ID</span>
                <input
                  type="text"
                  value={newRoomId}
                  onChange={(e) => setNewRoomId(e.target.value)}
                  placeholder="CR-401"
                  className="w-full px-2.5 py-1.5 text-xs font-mono border border-slate-200 rounded"
                />
              </label>
              <label className="block space-y-1">
                <span className="text-[11px] font-medium text-slate-600">Name</span>
                <input
                  type="text"
                  value={newRoomName}
                  onChange={(e) => setNewRoomName(e.target.value)}
                  placeholder="Lecture Hall 401"
                  className="w-full px-2.5 py-1.5 text-xs border border-slate-200 rounded"
                />
              </label>
              <label className="block space-y-1">
                <span className="text-[11px] font-medium text-slate-600">Type</span>
                <select
                  value={newRoomType}
                  onChange={(e) => setNewRoomType(e.target.value as RoomType)}
                  className="w-full px-2 py-1.5 text-xs border border-slate-200 rounded"
                >
                  <option value="CLASSROOM">CLASSROOM</option>
                  <option value="LABORATORY">LABORATORY</option>
                </select>
              </label>
              <label className="block space-y-1">
                <span className="text-[11px] font-medium text-slate-600">Capacity</span>
                <input
                  type="number"
                  min={10}
                  max={300}
                  value={newRoomCap}
                  onChange={(e) => setNewRoomCap(parseInt(e.target.value || "60", 10))}
                  className="w-full px-2.5 py-1.5 text-xs font-mono border border-slate-200 rounded"
                />
              </label>
              <label className="block space-y-1">
                <span className="text-[11px] font-medium text-slate-600">Tags</span>
                <input
                  type="text"
                  value={newRoomTags}
                  onChange={(e) => setNewRoomTags(e.target.value)}
                  placeholder="python, gpu"
                  className="w-full px-2.5 py-1.5 text-xs font-mono border border-slate-200 rounded"
                />
              </label>
              <button
                type="button"
                onClick={handleAddRoom}
                className="inline-flex items-center justify-center gap-1 px-3 py-1.5 text-xs font-medium text-white bg-slate-900 hover:bg-slate-800 rounded h-[30px]"
              >
                <Plus className="w-3.5 h-3.5" />
                Add Room
              </button>
            </div>
          </section>

          <section className="bg-white border border-slate-200 rounded-lg overflow-hidden">
            <table className="w-full text-xs text-left border-collapse">
              <thead className="bg-slate-50 border-b border-slate-200 text-slate-600">
                <tr>
                  <th className="px-3 py-2 font-medium">Room ID</th>
                  <th className="px-3 py-2 font-medium">Type</th>
                  <th className="px-3 py-2 font-medium">Capacity</th>
                  <th className="px-3 py-2 font-medium">Tags</th>
                  <th className="px-3 py-2 font-medium text-right">Utilized</th>
                  <th className="px-3 py-2 font-medium">Blocked Slots</th>
                  <th className="px-3 py-2 font-medium text-right">Remove</th>
                </tr>
              </thead>
              <tbody>
                {problem.rooms.map((r) => {
                  const blockKey = `r:${r.id}`;
                  const isOpen = expandedBlockKey === blockKey;
                  return (
                    <Fragment key={r.id}>
                      <tr className="border-b border-slate-100">
                        <td className="px-3 py-2 font-mono font-medium text-slate-800">{r.id}</td>
                        <td className="px-3 py-2">
                          <select
                            value={r.room_type}
                            onChange={(e) =>
                              updateRoom(r.id, { room_type: e.target.value as RoomType })
                            }
                            className="px-2 py-1 text-xs border border-slate-200 rounded"
                          >
                            <option value="CLASSROOM">Classroom</option>
                            <option value="LABORATORY">Laboratory</option>
                          </select>
                        </td>
                        <td className="px-3 py-2">
                          <input
                            type="number"
                            min={10}
                            max={300}
                            value={r.capacity}
                            onChange={(e) =>
                              updateRoom(r.id, {
                                capacity: Math.max(10, parseInt(e.target.value || "25", 10)),
                              })
                            }
                            className="w-20 px-2 py-1 text-xs font-mono tabular-nums border border-slate-200 rounded"
                          />
                        </td>
                        <td className="px-3 py-2">
                          <input
                            type="text"
                            value={r.tags.join(", ")}
                            onChange={(e) =>
                              updateRoom(r.id, {
                                tags: e.target.value
                                  .split(",")
                                  .map((x) => x.trim().toLowerCase())
                                  .filter(Boolean),
                              })
                            }
                            placeholder="none"
                            className="w-40 px-2 py-1 text-xs font-mono border border-slate-200 rounded"
                          />
                        </td>
                        <td className="px-3 py-2 text-right font-mono tabular-nums text-slate-800">
                          {roomAssignedHours.get(r.id) ?? 0}h
                        </td>
                        <td className="px-3 py-2">
                          <button
                            type="button"
                            onClick={() => setExpandedBlockKey(isOpen ? null : blockKey)}
                            className="inline-flex items-center gap-1 px-2 py-1 text-xs border border-slate-200 rounded hover:bg-slate-50 font-mono"
                          >
                            <CalendarX2 className="w-3 h-3" />
                            {r.blocked_slots.length} blocked
                          </button>
                        </td>
                        <td className="px-3 py-2 text-right">
                          <button
                            type="button"
                            onClick={() => deleteRoom(r.id)}
                            aria-label={`Delete room ${r.id}`}
                            className="p-1 text-slate-400 hover:text-rose-700"
                          >
                            <Trash2 className="w-3.5 h-3.5" />
                          </button>
                        </td>
                      </tr>
                      {isOpen && (
                        <tr key={`${r.id}-blk`} className="border-b border-slate-200">
                          <td colSpan={7} className="p-3">
                            <BlockedSlotEditor
                              config={problem.config}
                              blockedSlots={r.blocked_slots}
                              onChange={(nextSlots) =>
                                updateRoom(r.id, { blocked_slots: nextSlots })
                              }
                            />
                          </td>
                        </tr>
                      )}
                    </Fragment>
                  );
                })}
              </tbody>
            </table>
          </section>
        </div>
      )}

      {section === "divisions" && (
        <div className="space-y-5">
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
            <section className="bg-white border border-slate-200 rounded-lg p-4 space-y-3">
              <h3 className="text-xs font-semibold text-slate-900 uppercase tracking-wide">
                Add Division
              </h3>
              <div className="grid grid-cols-2 sm:grid-cols-5 gap-2 items-end">
                <label className="block space-y-1">
                  <span className="text-[11px] font-medium text-slate-600">Division ID</span>
                  <input
                    type="text"
                    value={newClassId}
                    onChange={(e) => setNewClassId(e.target.value)}
                    placeholder="SY-DS-C"
                    className="w-full px-2 py-1.5 text-xs font-mono border border-slate-200 rounded"
                  />
                </label>
                <label className="block space-y-1">
                  <span className="text-[11px] font-medium text-slate-600">Display Name</span>
                  <input
                    type="text"
                    value={newClassName}
                    onChange={(e) => setNewClassName(e.target.value)}
                    placeholder="SY DS Div C"
                    className="w-full px-2 py-1.5 text-xs border border-slate-200 rounded"
                  />
                </label>
                <label className="block space-y-1">
                  <span className="text-[11px] font-medium text-slate-600">Strength</span>
                  <input
                    type="number"
                    min={10}
                    max={200}
                    value={newClassStrength}
                    onChange={(e) => setNewClassStrength(parseInt(e.target.value || "60", 10))}
                    className="w-full px-2 py-1.5 text-xs font-mono border border-slate-200 rounded"
                  />
                </label>
                <label className="block space-y-1">
                  <span className="text-[11px] font-medium text-slate-600">Max/Day</span>
                  <input
                    type="number"
                    min={1}
                    max={10}
                    value={newClassMaxDay}
                    onChange={(e) => setNewClassMaxDay(parseInt(e.target.value || "7", 10))}
                    className="w-full px-2 py-1.5 text-xs font-mono border border-slate-200 rounded"
                  />
                </label>
                <button
                  type="button"
                  onClick={handleAddDivision}
                  className="inline-flex items-center justify-center gap-1 px-3 py-1.5 text-xs font-medium text-white bg-slate-900 hover:bg-slate-800 rounded h-[30px]"
                >
                  <Plus className="w-3.5 h-3.5" />
                  Add
                </button>
              </div>
            </section>

            <section className="bg-white border border-slate-200 rounded-lg p-4 space-y-3">
              <h3 className="text-xs font-semibold text-slate-900 uppercase tracking-wide">
                Add Practical Batch
              </h3>
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 items-end">
                <label className="block space-y-1">
                  <span className="text-[11px] font-medium text-slate-600">Division</span>
                  <select
                    value={activeNewBatchClassId}
                    onChange={(e) => setNewBatchClassId(e.target.value)}
                    className="w-full px-2 py-1.5 text-xs font-mono border border-slate-200 rounded"
                  >
                    {problem.classes.map((c) => (
                      <option key={c.id} value={c.id}>
                        {c.id}
                      </option>
                    ))}
                  </select>
                </label>
                <label className="block space-y-1">
                  <span className="text-[11px] font-medium text-slate-600">Batch ID</span>
                  <input
                    type="text"
                    value={newBatchId}
                    onChange={(e) => setNewBatchId(e.target.value)}
                    placeholder="SY-DS-A-B4"
                    className="w-full px-2 py-1.5 text-xs font-mono border border-slate-200 rounded"
                  />
                </label>
                <label className="block space-y-1">
                  <span className="text-[11px] font-medium text-slate-600">Strength</span>
                  <input
                    type="number"
                    min={5}
                    max={60}
                    value={newBatchStrength}
                    onChange={(e) => setNewBatchStrength(parseInt(e.target.value || "20", 10))}
                    className="w-full px-2 py-1.5 text-xs font-mono border border-slate-200 rounded"
                  />
                </label>
                <button
                  type="button"
                  onClick={handleAddBatch}
                  className="inline-flex items-center justify-center gap-1 px-3 py-1.5 text-xs font-medium text-white bg-slate-900 hover:bg-slate-800 rounded h-[30px]"
                >
                  <Plus className="w-3.5 h-3.5" />
                  Add Batch
                </button>
              </div>
            </section>
          </div>

          <section className="bg-white border border-slate-200 rounded-lg overflow-hidden">
            <table className="w-full text-xs text-left border-collapse">
              <thead className="bg-slate-50 border-b border-slate-200 text-slate-600">
                <tr>
                  <th className="px-3 py-2 font-medium">Division ID</th>
                  <th className="px-3 py-2 font-medium">Strength</th>
                  <th className="px-3 py-2 font-medium">Max Hrs / Day</th>
                  <th className="px-3 py-2 font-medium">Batches</th>
                  <th className="px-3 py-2 font-medium">Blocked Slots</th>
                  <th className="px-3 py-2 font-medium text-right">Remove</th>
                </tr>
              </thead>
              <tbody>
                {problem.classes.map((cls) => {
                  const divBatches = problem.batches.filter((b) => b.class_id === cls.id);
                  const blockKey = `c:${cls.id}`;
                  const isOpen = expandedBlockKey === blockKey;
                  return (
                    <Fragment key={cls.id}>
                      <tr className="border-b border-slate-100">
                        <td className="px-3 py-2 font-mono font-medium text-slate-900">{cls.id}</td>
                        <td className="px-3 py-2">
                          <input
                            type="number"
                            min={10}
                            max={200}
                            value={cls.strength}
                            onChange={(e) =>
                              updateDivision(cls.id, {
                                strength: Math.max(10, parseInt(e.target.value || "60", 10)),
                              })
                            }
                            className="w-20 px-2 py-1 text-xs font-mono tabular-nums border border-slate-200 rounded"
                          />
                        </td>
                        <td className="px-3 py-2">
                          <input
                            type="number"
                            min={1}
                            max={12}
                            value={cls.max_daily_hours}
                            onChange={(e) =>
                              updateDivision(cls.id, {
                                max_daily_hours: Math.max(1, parseInt(e.target.value || "7", 10)),
                              })
                            }
                            className="w-16 px-2 py-1 text-xs font-mono tabular-nums border border-slate-200 rounded"
                          />
                        </td>
                        <td className="px-3 py-2 font-mono text-slate-600">
                          {divBatches.length > 0
                            ? divBatches.map((b) => `${b.id} (${b.strength})`).join(" · ")
                            : "None"}
                        </td>
                        <td className="px-3 py-2">
                          <button
                            type="button"
                            onClick={() => setExpandedBlockKey(isOpen ? null : blockKey)}
                            className="inline-flex items-center gap-1 px-2 py-1 text-xs border border-slate-200 rounded hover:bg-slate-50 font-mono"
                          >
                            <CalendarX2 className="w-3 h-3" />
                            {cls.blocked_slots.length} blocked
                          </button>
                        </td>
                        <td className="px-3 py-2 text-right">
                          <button
                            type="button"
                            onClick={() => deleteDivision(cls.id)}
                            aria-label={`Delete division ${cls.id}`}
                            className="p-1 text-slate-400 hover:text-rose-700"
                          >
                            <Trash2 className="w-3.5 h-3.5" />
                          </button>
                        </td>
                      </tr>
                      {isOpen && (
                        <tr key={`${cls.id}-blk`} className="border-b border-slate-200">
                          <td colSpan={6} className="p-3">
                            <BlockedSlotEditor
                              config={problem.config}
                              blockedSlots={cls.blocked_slots}
                              onChange={(nextSlots) =>
                                updateDivision(cls.id, { blocked_slots: nextSlots })
                              }
                            />
                          </td>
                        </tr>
                      )}
                    </Fragment>
                  );
                })}
              </tbody>
            </table>
          </section>
        </div>
      )}

      {section === "subjects" && (
        <div className="space-y-5">
          <section className="bg-white border border-slate-200 rounded-lg p-4 space-y-3">
            <h3 className="text-xs font-semibold text-slate-900 uppercase tracking-wide">
              Add Subject
            </h3>
            <div className="grid grid-cols-2 sm:grid-cols-5 gap-2.5 items-end">
              <label className="block space-y-1">
                <span className="text-[11px] font-medium text-slate-600">Subject Code</span>
                <input
                  type="text"
                  value={newSubjCode}
                  onChange={(e) => setNewSubjCode(e.target.value)}
                  placeholder="DS305"
                  className="w-full px-2.5 py-1.5 text-xs font-mono border border-slate-200 rounded"
                />
              </label>
              <label className="block space-y-1 sm:col-span-2">
                <span className="text-[11px] font-medium text-slate-600">Subject Name</span>
                <input
                  type="text"
                  value={newSubjName}
                  onChange={(e) => setNewSubjName(e.target.value)}
                  placeholder="Deep Learning Systems"
                  className="w-full px-2.5 py-1.5 text-xs border border-slate-200 rounded"
                />
              </label>
              <label className="block space-y-1">
                <span className="text-[11px] font-medium text-slate-600">Max Lectures / Day</span>
                <input
                  type="number"
                  min={1}
                  max={4}
                  value={newSubjMaxDaily}
                  onChange={(e) => setNewSubjMaxDaily(parseInt(e.target.value || "1", 10))}
                  className="w-full px-2.5 py-1.5 text-xs font-mono border border-slate-200 rounded"
                />
              </label>
              <button
                type="button"
                onClick={handleAddSubject}
                className="inline-flex items-center justify-center gap-1 px-3 py-1.5 text-xs font-medium text-white bg-slate-900 hover:bg-slate-800 rounded h-[30px]"
              >
                <Plus className="w-3.5 h-3.5" />
                Add Subject
              </button>
            </div>
          </section>

          <section className="bg-white border border-slate-200 rounded-lg overflow-hidden">
            <table className="w-full text-xs text-left border-collapse">
              <thead className="bg-slate-50 border-b border-slate-200 text-slate-600">
                <tr>
                  <th className="px-3 py-2 font-medium">Code</th>
                  <th className="px-3 py-2 font-medium">Subject Name</th>
                  <th className="px-3 py-2 font-medium">Max Lectures / Day</th>
                  <th className="px-3 py-2 font-medium text-right">Remove</th>
                </tr>
              </thead>
              <tbody>
                {problem.subjects.map((s) => (
                  <tr key={s.code} className="border-b last:border-b-0 border-slate-100">
                    <td className="px-3 py-2 font-mono font-medium text-slate-900">{s.code}</td>
                    <td className="px-3 py-2">
                      <input
                        type="text"
                        value={s.name}
                        onChange={(e) =>
                          onUpdateProblem(
                            {
                              ...problem,
                              subjects: problem.subjects.map((item) =>
                                item.code === s.code ? { ...item, name: e.target.value } : item
                              ),
                            },
                            `Updated subject ${s.code}.`
                          )
                        }
                        className="w-full px-2 py-1 text-xs border border-slate-200 rounded"
                      />
                    </td>
                    <td className="px-3 py-2">
                      <input
                        type="number"
                        min={1}
                        max={4}
                        value={s.max_daily_lectures}
                        onChange={(e) =>
                          onUpdateProblem(
                            {
                              ...problem,
                              subjects: problem.subjects.map((item) =>
                                item.code === s.code
                                  ? {
                                      ...item,
                                      max_daily_lectures: Math.max(
                                        1,
                                        parseInt(e.target.value || "1", 10)
                                      ),
                                    }
                                  : item
                              ),
                            },
                            `Updated daily lecture cap for ${s.code}.`
                          )
                        }
                        className="w-16 px-2 py-1 text-xs font-mono tabular-nums border border-slate-200 rounded"
                      />
                    </td>
                    <td className="px-3 py-2 text-right">
                      <button
                        type="button"
                        onClick={() =>
                          onUpdateProblem(
                            {
                              ...problem,
                              subjects: problem.subjects.filter((item) => item.code !== s.code),
                              teaching_loads: problem.teaching_loads.filter(
                                (l) => l.subject_code !== s.code
                              ),
                            },
                            `Removed subject ${s.code} and its teaching loads.`
                          )
                        }
                        aria-label={`Delete subject ${s.code}`}
                        className="p-1 text-slate-400 hover:text-rose-700"
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </section>
        </div>
      )}
    </div>
  );
}
