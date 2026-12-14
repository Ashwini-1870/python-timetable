"""Data schemas and 20 hard constraint definitions for the CSP timetable engine."""

from __future__ import annotations

from enum import Enum
from typing import Any, Callable, Optional, Union, get_args, get_origin, get_type_hints

try:
    from pydantic import BaseModel, ConfigDict, Field, model_validator

    PYDANTIC_AVAILABLE = True
except ImportError:  # pragma: no cover - stdlib fallback when pydantic is not installed
    import copy
    import dataclasses

    PYDANTIC_AVAILABLE = False

    class ConfigDict(dict):
        def __init__(self, **kwargs: Any) -> None:
            super().__init__(**kwargs)

    class _FieldInfo:
        def __init__(
            self,
            default: Any = ...,
            default_factory: Optional[Callable[[], Any]] = None,
            description: str = "",
            ge: Optional[float] = None,
            le: Optional[float] = None,
            gt: Optional[float] = None,
            min_length: Optional[int] = None,
            **_: Any,
        ) -> None:
            self.default = default
            self.default_factory = default_factory
            self.description = description
            self.ge = ge
            self.le = le
            self.gt = gt
            self.min_length = min_length

    _MISSING = object()

    def Field(default: Any = ..., **kwargs: Any) -> Any:
        return _FieldInfo(default=default, **kwargs)

    def model_validator(*, mode: str = "after") -> Callable[[Callable[..., Any]], Callable[..., Any]]:
        def decorator(fn: Callable[..., Any]) -> Callable[..., Any]:
            setattr(fn, "__model_validator_mode__", mode)
            return fn

        return decorator

    class BaseModel:
        model_config: ConfigDict = ConfigDict()

        def __init__(self, **data: Any) -> None:
            cls = type(self)
            hints = get_type_hints(cls)
            for name, hint in hints.items():
                if name.startswith("_") or name == "model_config":
                    continue
                raw_default = getattr(cls, name, _MISSING)
                if name in data:
                    val = data[name]
                elif isinstance(raw_default, _FieldInfo):
                    if raw_default.default_factory is not None:
                        val = raw_default.default_factory()
                    elif raw_default.default is not ...:
                        val = copy.deepcopy(raw_default.default)
                    else:
                        raise ValueError(f"Missing required field '{name}' for {cls.__name__}")
                elif raw_default is not _MISSING:
                    val = copy.deepcopy(raw_default)
                else:
                    raise ValueError(f"Missing required field '{name}' for {cls.__name__}")
                setattr(self, name, self._coerce_value(val, hint))

            for attr_name in dir(cls):
                attr = getattr(cls, attr_name)
                if callable(attr) and getattr(attr, "__model_validator_mode__", None) == "after":
                    attr(self)

        @classmethod
        def _coerce_value(cls, val: Any, hint: Any) -> Any:
            if val is None:
                return None
            origin = get_origin(hint)
            args = get_args(hint)
            if origin is Union:
                non_none = [a for a in args if a is not type(None)]
                if len(non_none) == 1:
                    return cls._coerce_value(val, non_none[0])
            if origin in (list, set, tuple):
                elem_type = args[0] if args else Any
                coerced = [cls._coerce_value(item, elem_type) for item in val]
                if origin is set:
                    return set(coerced)
                if origin is tuple:
                    return tuple(coerced)
                return coerced
            if isinstance(hint, type) and issubclass(hint, Enum):
                return val if isinstance(val, hint) else hint(val)
            if isinstance(hint, type) and issubclass(hint, BaseModel):
                return val if isinstance(val, hint) else hint(**val)
            return val

        def model_dump(self) -> dict[str, Any]:
            def _dump(obj: Any) -> Any:
                if isinstance(obj, BaseModel):
                    return {
                        k: _dump(getattr(obj, k))
                        for k in get_type_hints(type(obj))
                        if not k.startswith("_") and k != "model_config"
                    }
                if isinstance(obj, Enum):
                    return obj.value
                if isinstance(obj, list):
                    return [_dump(x) for x in obj]
                if isinstance(obj, tuple):
                    return [_dump(x) for x in obj]
                if isinstance(obj, set):
                    return sorted(_dump(x) for x in obj)
                if isinstance(obj, dict):
                    return {k: _dump(v) for k, v in obj.items()}
                if dataclasses.is_dataclass(obj):
                    return dataclasses.asdict(obj)
                return obj

            return _dump(self)

        @classmethod
        def model_validate(cls, obj: Any) -> "BaseModel":
            if isinstance(obj, cls):
                return obj
            if isinstance(obj, dict):
                return cls(**obj)
            raise TypeError(f"Cannot validate {type(obj)} as {cls.__name__}")

        @classmethod
        def model_json_schema(cls) -> dict[str, Any]:
            return {"title": cls.__name__, "type": "object"}


class RoomType(str, Enum):
    CLASSROOM = "CLASSROOM"
    LABORATORY = "LABORATORY"


class SessionType(str, Enum):
    LECTURE = "LECTURE"
    PRACTICAL = "PRACTICAL"


class SolverStatus(str, Enum):
    FEASIBLE = "FEASIBLE"
    INFEASIBLE = "INFEASIBLE"
    TIMEOUT = "TIMEOUT"
    CANCELLED = "CANCELLED"


class HardConstraintDefinition(BaseModel):
    code: str
    name: str
    description: str


HARD_CONSTRAINTS: tuple[HardConstraintDefinition, ...] = (
    HardConstraintDefinition(
        code="HC01",
        name="Complete Session Coverage",
        description="Every required weekly lecture (1-hour) and batch practical (2-hour) session must be scheduled exactly once.",
    ),
    HardConstraintDefinition(
        code="HC02",
        name="Day and Period Bounds",
        description="Every scheduled session must fall completely within valid working days and periods.",
    ),
    HardConstraintDefinition(
        code="HC03",
        name="Break and Lunch Non-Overlap",
        description="No session may occupy or span across designated break or lunch periods.",
    ),
    HardConstraintDefinition(
        code="HC04",
        name="Teacher Single-Booking",
        description="A teacher cannot be assigned to two overlapping sessions in the same day and period.",
    ),
    HardConstraintDefinition(
        code="HC05",
        name="Teacher Blocked Slots",
        description="No teacher may be scheduled during their explicitly blocked or unavailable slots.",
    ),
    HardConstraintDefinition(
        code="HC06",
        name="Teacher Max Daily Hours",
        description="A teacher's total scheduled hours on any single day must not exceed their daily limit.",
    ),
    HardConstraintDefinition(
        code="HC07",
        name="Teacher Max Weekly Hours",
        description="A teacher's total scheduled hours across the week must not exceed their weekly limit.",
    ),
    HardConstraintDefinition(
        code="HC08",
        name="Room Single-Booking",
        description="A classroom or laboratory cannot host two overlapping sessions simultaneously.",
    ),
    HardConstraintDefinition(
        code="HC09",
        name="Room Type Compatibility",
        description="Lectures must be scheduled in classrooms and practicals must be scheduled in laboratories.",
    ),
    HardConstraintDefinition(
        code="HC10",
        name="Room Capacity Sufficiency",
        description="Assigned room capacity must be greater than or equal to the class or batch student strength.",
    ),
    HardConstraintDefinition(
        code="HC11",
        name="Room Blocked Slots",
        description="No session may use a classroom or laboratory during its blocked maintenance/reserved periods.",
    ),
    HardConstraintDefinition(
        code="HC12",
        name="Class Lecture Exclusivity",
        description="A class division cannot attend two lectures simultaneously or a lecture while any of its batches is in a practical.",
    ),
    HardConstraintDefinition(
        code="HC13",
        name="Batch Practical Exclusivity",
        description="A student batch cannot attend two overlapping practical sessions or a practical and a lecture simultaneously.",
    ),
    HardConstraintDefinition(
        code="HC14",
        name="Parallel Batch Practical Synchronization",
        description="Batch practicals belonging to the same class division must share exact 2-hour windows without staggered partial overlaps.",
    ),
    HardConstraintDefinition(
        code="HC15",
        name="Contiguous Practical Block",
        description="Every 2-hour practical session must occupy two strictly consecutive periods on the same day.",
    ),
    HardConstraintDefinition(
        code="HC16",
        name="Class Blocked Slots",
        description="No lecture or practical for a class division may occur in any of its blocked periods.",
    ),
    HardConstraintDefinition(
        code="HC17",
        name="Fixed Activity Pinning",
        description="Pre-assigned fixed activities must appear at their exact designated day, start period, and room (if specified).",
    ),
    HardConstraintDefinition(
        code="HC18",
        name="Daily Subject Lecture Cap",
        description="A class division cannot exceed the maximum allowed lectures per day for the same subject.",
    ),
    HardConstraintDefinition(
        code="HC19",
        name="Batch Daily Subject Practical Uniqueness",
        description="A batch cannot have multiple practical sessions of the same subject on the same day or exceed daily batch practical bounds.",
    ),
    HardConstraintDefinition(
        code="HC20",
        name="Class Daily Workload Bounds",
        description="Total daily teaching hours for each class division must not exceed its maximum daily hours.",
    ),
)


class TimeSlot(BaseModel):
    day: int = Field(..., ge=0, description="Zero-based working day index (0=Mon).")
    period: int = Field(..., ge=0, description="Zero-based period index within day.")


class FixedSlotSpec(BaseModel):
    day: int = Field(..., ge=0)
    start_period: int = Field(..., ge=0)
    room_id: Optional[str] = None
    teacher_id: Optional[str] = None


class Teacher(BaseModel):
    id: str = Field(..., min_length=1)
    name: str = Field(..., min_length=1)
    short_code: Optional[str] = None
    max_daily_hours: int = Field(default=6, ge=1)
    max_weekly_hours: int = Field(default=20, ge=1)
    blocked_slots: list[TimeSlot] = Field(default_factory=list)


class Room(BaseModel):
    id: str = Field(..., min_length=1)
    name: str = Field(..., min_length=1)
    room_type: RoomType
    capacity: int = Field(..., ge=1)
    tags: list[str] = Field(default_factory=list)
    blocked_slots: list[TimeSlot] = Field(default_factory=list)


class Batch(BaseModel):
    id: str = Field(..., min_length=1)
    name: str = Field(..., min_length=1)
    class_id: str = Field(..., min_length=1)
    strength: int = Field(default=25, ge=1)


class ClassDivision(BaseModel):
    id: str = Field(..., min_length=1)
    name: str = Field(..., min_length=1)
    year_group: str = Field(default="DS")
    strength: int = Field(default=60, ge=1)
    max_daily_hours: int = Field(default=7, ge=1)
    blocked_slots: list[TimeSlot] = Field(default_factory=list)


class Subject(BaseModel):
    code: str = Field(..., min_length=1)
    name: str = Field(..., min_length=1)
    max_daily_lectures: int = Field(default=1, ge=1)


class TeachingLoadEntry(BaseModel):
    id: str = Field(..., min_length=1)
    class_id: str = Field(..., min_length=1)
    subject_code: str = Field(..., min_length=1)
    subject_name: Optional[str] = None
    session_type: SessionType
    weekly_hours: int = Field(..., ge=1)
    teacher_id: str = Field(..., min_length=1)
    candidate_teacher_ids: list[str] = Field(default_factory=list)
    batch_id: Optional[str] = None
    required_room_tags: list[str] = Field(default_factory=list)
    fixed_slot: Optional[FixedSlotSpec] = None
    is_fixed: bool = False

    @model_validator(mode="after")
    def _validate_load_entry(self) -> "TeachingLoadEntry":
        if self.session_type == SessionType.PRACTICAL:
            if not self.batch_id:
                raise ValueError(f"Practical load '{self.id}' must specify batch_id.")
            if self.weekly_hours % 2 != 0:
                raise ValueError(
                    f"Practical load '{self.id}' weekly_hours ({self.weekly_hours}) must be a multiple of 2."
                )
        if self.fixed_slot is not None:
            self.is_fixed = True
        return self


class ScheduleConfig(BaseModel):
    days: list[str] = Field(default_factory=lambda: ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"])
    periods_per_day: int = Field(default=8, ge=1, le=14)
    period_labels: list[str] = Field(
        default_factory=lambda: [
            "09:00-10:00",
            "10:00-11:00",
            "11:00-12:00",
            "12:00-13:00",
            "13:00-14:00",
            "14:00-15:00",
            "15:00-16:00",
            "16:00-17:00",
        ]
    )
    break_periods: list[int] = Field(default_factory=lambda: [4])
    max_daily_practicals_per_batch: int = Field(default=2, ge=1)
    timeout_seconds: float = Field(default=15.0, gt=0.0)


class TimetableProblem(BaseModel):
    config: ScheduleConfig = Field(default_factory=ScheduleConfig)
    teachers: list[Teacher] = Field(default_factory=list)
    rooms: list[Room] = Field(default_factory=list)
    classes: list[ClassDivision] = Field(default_factory=list)
    batches: list[Batch] = Field(default_factory=list)
    subjects: list[Subject] = Field(default_factory=list)
    teaching_loads: list[TeachingLoadEntry] = Field(default_factory=list)


class ScheduledSession(BaseModel):
    variable_id: int
    load_id: str
    class_id: str
    subject_code: str
    subject_name: str
    session_type: SessionType
    day: int
    day_name: str
    start_period: int
    duration: int
    teacher_id: str
    teacher_name: str
    room_id: str
    room_name: str
    batch_id: Optional[str] = None
    is_fixed: bool = False


class FeasibilityIssue(BaseModel):
    severity: str
    constraint_code: str
    entity: str
    message: str


class FeasibilityReport(BaseModel):
    is_feasible: bool
    issues: list[FeasibilityIssue] = Field(default_factory=list)
    summary: dict[str, Any] = Field(default_factory=dict)


class ConstraintCheckResult(BaseModel):
    code: str
    name: str
    passed: bool
    violations: list[str] = Field(default_factory=list)


class VerificationReport(BaseModel):
    is_feasible: bool
    total_constraints: int = 20
    passed_count: int = 0
    failed_count: int = 0
    results: list[ConstraintCheckResult] = Field(default_factory=list)


class SolverMetrics(BaseModel):
    variables_count: int = 0
    total_initial_candidates: int = 0
    nodes_explored: int = 0
    backtracks: int = 0
    forward_prunings: int = 0
    pigeonhole_prunings: int = 0
    cache_hits: int = 0
    cache_entries: int = 0
    elapsed_ms: float = 0.0


class TimetableResult(BaseModel):
    status: SolverStatus
    message: str
    sessions: list[ScheduledSession] = Field(default_factory=list)
    feasibility: Optional[FeasibilityReport] = None
    verification: Optional[VerificationReport] = None
    metrics: SolverMetrics = Field(default_factory=SolverMetrics)


class ExtractedLoadRow(BaseModel):
    class_id: str = Field(..., description="Class or division ID such as FY-DS, SY-DS-A, SY-DS-B, TY-DS-A, TY-DS-B, BTech-DS.")
    subject_code: str = Field(..., description="Subject code such as DS101, ML302.")
    subject_name: str = Field(..., description="Full subject title.")
    session_type: SessionType = Field(..., description="LECTURE for 1-hour lectures or PRACTICAL for 2-hour batch labs.")
    weekly_hours: int = Field(..., ge=1, description="Total weekly hours (must be even for PRACTICAL).")
    teacher_id: str = Field(..., description="Primary assigned faculty ID or code.")
    teacher_name: Optional[str] = Field(default=None, description="Faculty full name if present.")
    batch_id: Optional[str] = Field(default=None, description="Batch ID (e.g., SY-DS-A-B1) required when session_type is PRACTICAL.")
    required_room_tags: list[str] = Field(default_factory=list, description="Optional lab/room equipment tags such as gpu, db, cloud.")


class TeachingLoadExtractionResult(BaseModel):
    source_summary: str = Field(..., description="Brief summary of the parsed document or table.")
    rows: list[ExtractedLoadRow] = Field(default_factory=list)
