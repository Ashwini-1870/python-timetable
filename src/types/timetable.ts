export type RoomType = "CLASSROOM" | "LABORATORY";
export type SessionType = "LECTURE" | "PRACTICAL";
export type SolverStatus = "FEASIBLE" | "INFEASIBLE" | "TIMEOUT" | "CANCELLED";

export interface TimeSlot {
  day: number;
  period: number;
}

export interface FixedSlotSpec {
  day: number;
  start_period: number;
  room_id?: string | null;
  teacher_id?: string | null;
}

export interface Teacher {
  id: string;
  name: string;
  short_code?: string | null;
  max_daily_hours: number;
  max_weekly_hours: number;
  blocked_slots: TimeSlot[];
}

export interface Room {
  id: string;
  name: string;
  room_type: RoomType;
  capacity: number;
  tags: string[];
  blocked_slots: TimeSlot[];
}

export interface Batch {
  id: string;
  name: string;
  class_id: string;
  strength: number;
}

export interface ClassDivision {
  id: string;
  name: string;
  year_group: string;
  strength: number;
  max_daily_hours: number;
  blocked_slots: TimeSlot[];
}

export interface Subject {
  code: string;
  name: string;
  max_daily_lectures: number;
}

export interface TeachingLoadEntry {
  id: string;
  class_id: string;
  subject_code: string;
  subject_name?: string | null;
  session_type: SessionType;
  weekly_hours: number;
  teacher_id: string;
  candidate_teacher_ids: string[];
  batch_id?: string | null;
  required_room_tags: string[];
  fixed_slot?: FixedSlotSpec | null;
  is_fixed: boolean;
}

export interface ScheduleConfig {
  days: string[];
  periods_per_day: number;
  period_labels: string[];
  break_periods: number[];
  max_daily_practicals_per_batch: number;
  timeout_seconds: number;
}

export interface TimetableProblem {
  config: ScheduleConfig;
  teachers: Teacher[];
  rooms: Room[];
  classes: ClassDivision[];
  batches: Batch[];
  subjects: Subject[];
  teaching_loads: TeachingLoadEntry[];
}

export interface ScheduledSession {
  variable_id: number;
  load_id: string;
  class_id: string;
  subject_code: string;
  subject_name: string;
  session_type: SessionType;
  day: number;
  day_name: string;
  start_period: number;
  duration: number;
  teacher_id: string;
  teacher_name: string;
  room_id: string;
  room_name: string;
  batch_id?: string | null;
  is_fixed: boolean;
}

export interface FeasibilityIssue {
  severity: string;
  constraint_code: string;
  entity: string;
  message: string;
}

export interface FeasibilityReport {
  is_feasible: boolean;
  issues: FeasibilityIssue[];
  summary: Record<string, number>;
}

export interface ConstraintCheckResult {
  code: string;
  name: string;
  passed: boolean;
  violations: string[];
}

export interface VerificationReport {
  is_feasible: boolean;
  total_constraints: number;
  passed_count: number;
  failed_count: number;
  results: ConstraintCheckResult[];
}

export interface SolverMetrics {
  variables_count: number;
  total_initial_candidates: number;
  nodes_explored: number;
  backtracks: number;
  forward_prunings: number;
  pigeonhole_prunings: number;
  cache_hits: number;
  cache_entries: number;
  elapsed_ms: number;
}

export interface TimetableResult {
  status: SolverStatus;
  message: string;
  sessions: ScheduledSession[];
  feasibility?: FeasibilityReport | null;
  verification?: VerificationReport | null;
  metrics: SolverMetrics;
}

export interface HardConstraintDefinition {
  code: string;
  name: string;
  description: string;
}
