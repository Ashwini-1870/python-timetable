import type { User } from "firebase/auth";
import {
  collection,
  deleteDoc,
  doc,
  getDocs,
  limit,
  query,
  serverTimestamp,
  setDoc,
  Timestamp,
  updateDoc,
  where,
} from "firebase/firestore";
import type { TimetableProblem, TimetableResult } from "../types/timetable";
import { db, handleFirestoreError, OperationType } from "./firebase";

const LOCAL_HISTORY_KEY = "nexusgrid_timetable_history_v1";
const MAX_LOCAL_ITEMS = 12;

export interface TimetableHistoryItem {
  id: string;
  ownerId: string;
  title: string;
  sourceLabel: string;
  status: "FEASIBLE" | "INFEASIBLE" | "TIMEOUT" | "CANCELLED";
  divisionCount: number;
  sessionCount: number;
  totalWeeklyHours: number;
  passedConstraints: number;
  totalConstraints: number;
  elapsedMs: number;
  problem: TimetableProblem;
  result: TimetableResult;
  createdAtIso: string;
  storage: "cloud" | "local";
}

function stripUndefined<T>(value: T): T {
  if (Array.isArray(value)) {
    return value.map((item) => stripUndefined(item)) as unknown as T;
  }
  if (value !== null && typeof value === "object") {
    const out: Record<string, unknown> = {};
    for (const [k, v] of Object.entries(value as Record<string, unknown>)) {
      if (v !== undefined) {
        out[k] = stripUndefined(v);
      }
    }
    return out as T;
  }
  return value;
}

function sanitizeId(raw: string): string {
  const cleaned = raw.replace(/[^a-zA-Z0-9_\-]/g, "-").slice(0, 128);
  return cleaned || `run-${Date.now()}`;
}

function sanitizeText(raw: string, fallback: string): string {
  const trimmed = raw.trim().slice(0, 120);
  return trimmed || fallback;
}

export function loadLocalHistory(): TimetableHistoryItem[] {
  try {
    const raw = localStorage.getItem(LOCAL_HISTORY_KEY);
    if (!raw) return [];
    const parsed = JSON.parse(raw) as TimetableHistoryItem[];
    return Array.isArray(parsed) ? parsed : [];
  } catch {
    return [];
  }
}

export function saveLocalHistory(items: TimetableHistoryItem[]): void {
  const capped = items.slice(0, MAX_LOCAL_ITEMS);
  for (const limitCount of [capped.length, 6, 3, 1]) {
    try {
      localStorage.setItem(LOCAL_HISTORY_KEY, JSON.stringify(capped.slice(0, limitCount)));
      return;
    } catch {
      // Retry with fewer oldest snapshots on QuotaExceededError
    }
  }
}

export function buildSnapshotFromRun(
  problem: TimetableProblem,
  result: TimetableResult,
  sourceLabel: string,
  customTitle?: string,
  ownerId = "local"
): TimetableHistoryItem {
  const totalWeeklyHours = problem.teaching_loads.reduce((acc, l) => acc + l.weekly_hours, 0);
  const nowIso = new Date().toISOString();
  const id = sanitizeId(`tt_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`);
  const divCount = new Set(result.sessions.map((s) => s.class_id)).size || problem.classes.length;
  const defaultTitle = `${divCount} Divs · ${totalWeeklyHours}h · ${sourceLabel}`;

  return {
    id,
    ownerId: sanitizeId(ownerId),
    title: sanitizeText(customTitle || defaultTitle, "Generated Timetable"),
    sourceLabel: sanitizeText(sourceLabel, "Manual Run"),
    status: result.status,
    divisionCount: divCount,
    sessionCount: result.sessions.length,
    totalWeeklyHours,
    passedConstraints: result.verification?.passed_count ?? 0,
    totalConstraints: result.verification?.total_constraints ?? 20,
    elapsedMs: Math.max(0, result.metrics?.elapsed_ms ?? 0),
    problem: stripUndefined(problem),
    result: stripUndefined(result),
    createdAtIso: nowIso,
    storage: "local",
  };
}

export async function saveSnapshot(
  user: User | null,
  item: TimetableHistoryItem
): Promise<TimetableHistoryItem> {
  const existingLocal = loadLocalHistory().filter((x) => x.id !== item.id);
  const localRecord: TimetableHistoryItem = { ...item, storage: "local" };
  saveLocalHistory([localRecord, ...existingLocal]);

  if (!user || !user.emailVerified) {
    return localRecord;
  }

  const colPath = `users/${user.uid}/timetables`;
  const docRef = doc(db, "users", user.uid, "timetables", item.id);
  const payload = {
    id: sanitizeId(item.id),
    ownerId: user.uid,
    title: sanitizeText(item.title, "Generated Timetable"),
    sourceLabel: sanitizeText(item.sourceLabel, "Manual Run"),
    status: item.status,
    divisionCount: Math.max(0, Math.round(item.divisionCount)),
    sessionCount: Math.max(0, Math.round(item.sessionCount)),
    totalWeeklyHours: Math.max(0, Math.round(item.totalWeeklyHours)),
    passedConstraints: Math.max(0, Math.round(item.passedConstraints)),
    totalConstraints: Math.max(0, Math.round(item.totalConstraints)),
    elapsedMs: Math.max(0, Number(item.elapsedMs) || 0),
    problem: stripUndefined(item.problem),
    result: stripUndefined(item.result),
    createdAt: serverTimestamp(),
    updatedAt: serverTimestamp(),
  };

  try {
    await setDoc(docRef, payload);
    return { ...item, ownerId: user.uid, storage: "cloud" };
  } catch (err) {
    handleFirestoreError(err, OperationType.CREATE, `${colPath}/${item.id}`);
  }
}

export async function loadCloudHistory(user: User): Promise<TimetableHistoryItem[]> {
  if (!user.emailVerified) return [];
  const colPath = `users/${user.uid}/timetables`;
  try {
    const q = query(
      collection(db, "users", user.uid, "timetables"),
      where("ownerId", "==", user.uid),
      limit(50)
    );
    const snap = await getDocs(q);
    const items: TimetableHistoryItem[] = [];
    snap.forEach((docSnap) => {
      const data = docSnap.data();
      const ts = data.createdAt;
      const createdAtIso =
        ts instanceof Timestamp ? ts.toDate().toISOString() : new Date().toISOString();
      items.push({
        id: String(data.id || docSnap.id),
        ownerId: String(data.ownerId || user.uid),
        title: String(data.title || "Generated Timetable"),
        sourceLabel: String(data.sourceLabel || "Cloud Run"),
        status: (data.status as TimetableHistoryItem["status"]) || "FEASIBLE",
        divisionCount: Number(data.divisionCount || 0),
        sessionCount: Number(data.sessionCount || 0),
        totalWeeklyHours: Number(data.totalWeeklyHours || 0),
        passedConstraints: Number(data.passedConstraints || 0),
        totalConstraints: Number(data.totalConstraints || 20),
        elapsedMs: Number(data.elapsedMs || 0),
        problem: data.problem as TimetableProblem,
        result: data.result as TimetableResult,
        createdAtIso,
        storage: "cloud",
      });
    });
    items.sort((a, b) => b.createdAtIso.localeCompare(a.createdAtIso));
    return items;
  } catch (err) {
    handleFirestoreError(err, OperationType.LIST, colPath);
  }
}

export async function renameHistoryItem(
  user: User | null,
  item: TimetableHistoryItem,
  nextTitle: string
): Promise<TimetableHistoryItem> {
  const cleanTitle = sanitizeText(nextTitle, item.title);
  const local = loadLocalHistory().map((x) =>
    x.id === item.id ? { ...x, title: cleanTitle } : x
  );
  saveLocalHistory(local);

  if (user && user.emailVerified && item.storage === "cloud") {
    const path = `users/${user.uid}/timetables/${item.id}`;
    try {
      await updateDoc(doc(db, "users", user.uid, "timetables", item.id), {
        title: cleanTitle,
        updatedAt: serverTimestamp(),
      });
    } catch (err) {
      handleFirestoreError(err, OperationType.UPDATE, path);
    }
  }
  return { ...item, title: cleanTitle };
}

export async function deleteHistoryItem(
  user: User | null,
  item: TimetableHistoryItem
): Promise<void> {
  const local = loadLocalHistory().filter((x) => x.id !== item.id);
  saveLocalHistory(local);

  if (user && user.emailVerified && item.storage === "cloud") {
    const path = `users/${user.uid}/timetables/${item.id}`;
    try {
      await deleteDoc(doc(db, "users", user.uid, "timetables", item.id));
    } catch (err) {
      handleFirestoreError(err, OperationType.DELETE, path);
    }
  }
}
