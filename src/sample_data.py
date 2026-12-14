"""Realistic Data Science department dataset across FY-DS, SY-DS-A, SY-DS-B, TY-DS-A, TY-DS-B, and BTech-DS."""

from __future__ import annotations

from src.models import (
    Batch,
    ClassDivision,
    FixedSlotSpec,
    Room,
    RoomType,
    ScheduleConfig,
    SessionType,
    Subject,
    Teacher,
    TeachingLoadEntry,
    TimeSlot,
    TimetableProblem,
)


def build_ds_department_problem() -> TimetableProblem:
    """Construct a complete, multi-year Data Science department scheduling problem."""
    config = ScheduleConfig(
        days=["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"],
        periods_per_day=8,
        period_labels=[
            "09:00-10:00",
            "10:00-11:00",
            "11:00-12:00",
            "12:00-13:00",
            "13:00-14:00 (Break)",
            "14:00-15:00",
            "15:00-16:00",
            "16:00-17:00",
        ],
        break_periods=[4],
        max_daily_practicals_per_batch=1,
        timeout_seconds=15.0,
    )

    teachers = [
        Teacher(id="T01", name="Dr. A. Kulkarni", short_code="AK", max_daily_hours=5, max_weekly_hours=18, blocked_slots=[TimeSlot(day=4, period=7)]),
        Teacher(id="T02", name="Prof. S. Deshmukh", short_code="SD", max_daily_hours=5, max_weekly_hours=18),
        Teacher(id="T03", name="Dr. R. Nair", short_code="RN", max_daily_hours=5, max_weekly_hours=18, blocked_slots=[TimeSlot(day=0, period=0)]),
        Teacher(id="T04", name="Prof. M. Joshi", short_code="MJ", max_daily_hours=5, max_weekly_hours=18),
        Teacher(id="T05", name="Prof. P. Verma", short_code="PV", max_daily_hours=5, max_weekly_hours=18),
        Teacher(id="T06", name="Dr. K. Iyer", short_code="KI", max_daily_hours=5, max_weekly_hours=18),
        Teacher(id="T07", name="Prof. N.Patel", short_code="NP", max_daily_hours=5, max_weekly_hours=18),
        Teacher(id="T08", name="Prof. V. Rao", short_code="VR", max_daily_hours=5, max_weekly_hours=18),
        Teacher(id="T09", name="Dr. T. Menon", short_code="TM", max_daily_hours=5, max_weekly_hours=18),
        Teacher(id="T10", name="Prof. D. Sharma", short_code="DS", max_daily_hours=5, max_weekly_hours=18),
        Teacher(id="T11", name="Prof. G. Chavan", short_code="GC", max_daily_hours=5, max_weekly_hours=18),
        Teacher(id="T12", name="Prof. H. Bansal", short_code="HB", max_daily_hours=5, max_weekly_hours=18),
        Teacher(id="T13", name="Dr. L. Gokhale", short_code="LG", max_daily_hours=5, max_weekly_hours=18),
        Teacher(id="T14", name="Prof. C. Mehta", short_code="CM", max_daily_hours=5, max_weekly_hours=18),
    ]

    rooms = [
        Room(id="CR-101", name="Lecture Hall 101", room_type=RoomType.CLASSROOM, capacity=75),
        Room(id="CR-102", name="Lecture Hall 102", room_type=RoomType.CLASSROOM, capacity=75),
        Room(id="CR-201", name="Lecture Hall 201", room_type=RoomType.CLASSROOM, capacity=70),
        Room(id="CR-202", name="Lecture Hall 202", room_type=RoomType.CLASSROOM, capacity=70),
        Room(id="CR-301", name="Seminar Room 301", room_type=RoomType.CLASSROOM, capacity=65),
        Room(id="CR-302", name="Seminar Room 302", room_type=RoomType.CLASSROOM, capacity=65),
        Room(id="LAB-DS1", name="Data Science Lab 1", room_type=RoomType.LABORATORY, capacity=26, tags=["python", "general"]),
        Room(id="LAB-DS2", name="Data Science Lab 2", room_type=RoomType.LABORATORY, capacity=26, tags=["python", "db"]),
        Room(id="LAB-AI1", name="AI & GPU Lab 1", room_type=RoomType.LABORATORY, capacity=26, tags=["gpu", "ml", "python"]),
        Room(id="LAB-AI2", name="AI & GPU Lab 2", room_type=RoomType.LABORATORY, capacity=26, tags=["gpu", "ml", "python"]),
        Room(id="LAB-BD1", name="Big Data & Cloud Lab 1", room_type=RoomType.LABORATORY, capacity=26, tags=["cloud", "bigdata", "db"]),
        Room(id="LAB-BD2", name="Big Data & Cloud Lab 2", room_type=RoomType.LABORATORY, capacity=26, tags=["cloud", "bigdata", "python"]),
    ]

    division_specs = [
        ("FY-DS", "First Year Data Science", "FY", 66),
        ("SY-DS-A", "Second Year DS Div A", "SY", 64),
        ("SY-DS-B", "Second Year DS Div B", "SY", 64),
        ("TY-DS-A", "Third Year DS Div A", "TY", 62),
        ("TY-DS-B", "Third Year DS Div B", "TY", 62),
        ("BTech-DS", "Final Year BTech DS", "BTech", 60),
    ]

    classes: list[ClassDivision] = []
    batches: list[Batch] = []
    for cid, cname, yg, strength in division_specs:
        classes.append(ClassDivision(id=cid, name=cname, year_group=yg, strength=strength, max_daily_hours=7))
        b_size = (strength + 2) // 3
        for b_num in range(1, 4):
            batches.append(Batch(id=f"{cid}-B{b_num}", name=f"{cid} Batch {b_num}", class_id=cid, strength=b_size))

    subjects = [
        # FY-DS
        Subject(code="DS101", name="Linear Algebra & Calculus", max_daily_lectures=1),
        Subject(code="DS102", name="Python Programming for DS", max_daily_lectures=1),
        Subject(code="DS103", name="Discrete Structures", max_daily_lectures=1),
        Subject(code="DS104", name="Digital Logic & Systems", max_daily_lectures=1),
        # SY-DS
        Subject(code="DS201", name="Data Structures & Algorithms", max_daily_lectures=1),
        Subject(code="DS202", name="Database Management Systems", max_daily_lectures=1),
        Subject(code="DS203", name="Probability & Statistical Inference", max_daily_lectures=1),
        Subject(code="DS204", name="Data Wrangling & Visualization", max_daily_lectures=1),
        # TY-DS
        Subject(code="DS301", name="Machine Learning", max_daily_lectures=1),
        Subject(code="DS302", name="Big Data Analytics", max_daily_lectures=1),
        Subject(code="DS303", name="Optimization Techniques", max_daily_lectures=1),
        Subject(code="DS304", name="Natural Language Processing", max_daily_lectures=1),
        # BTech-DS
        Subject(code="DS401", name="Deep Learning & Transformers", max_daily_lectures=1),
        Subject(code="DS402", name="MLOps & Cloud Deployment", max_daily_lectures=1),
        Subject(code="DS403", name="Reinforcement Learning", max_daily_lectures=1),
        Subject(code="DS404", name="Capstone Seminar", max_daily_lectures=1),
    ]

    loads: list[TeachingLoadEntry] = []
    counter = 1

    def add_lec(cid: str, scode: str, sname: str, tid: str, hrs: int, fixed: FixedSlotSpec | None = None) -> None:
        nonlocal counter
        loads.append(
            TeachingLoadEntry(
                id=f"L-{counter:03d}",
                class_id=cid,
                subject_code=scode,
                subject_name=sname,
                session_type=SessionType.LECTURE,
                weekly_hours=hrs,
                teacher_id=tid,
                fixed_slot=fixed,
                is_fixed=fixed is not None,
            )
        )
        counter += 1

    def add_prac(cid: str, scode: str, sname: str, batch_teachers: list[str], tags: list[str] | None = None) -> None:
        nonlocal counter
        for b_idx, tid in enumerate(batch_teachers, start=1):
            loads.append(
                TeachingLoadEntry(
                    id=f"P-{counter:03d}",
                    class_id=cid,
                    subject_code=scode,
                    subject_name=f"{sname} Lab",
                    session_type=SessionType.PRACTICAL,
                    weekly_hours=2,
                    teacher_id=tid,
                    batch_id=f"{cid}-B{b_idx}",
                    required_room_tags=tags or [],
                )
            )
            counter += 1

    # FY-DS: 12h lectures + 2 parallel practical blocks (4h) = 16h/week
    add_lec("FY-DS", "DS101", "Linear Algebra & Calculus", "T01", 3)
    add_lec("FY-DS", "DS102", "Python Programming for DS", "T02", 3)
    add_lec("FY-DS", "DS103", "Discrete Structures", "T03", 3)
    add_lec("FY-DS", "DS104", "Digital Logic & Systems", "T04", 3)
    add_prac("FY-DS", "DS102", "Python Programming for DS", ["T02", "T05", "T11"], ["python"])
    add_prac("FY-DS", "DS104", "Digital Logic & Systems", ["T04", "T12", "T14"], [])

    # SY-DS-A: 12h lectures + 2 parallel practical blocks (4h) = 16h/week
    add_lec("SY-DS-A", "DS201", "Data Structures & Algorithms", "T05", 3)
    add_lec("SY-DS-A", "DS202", "Database Management Systems", "T06", 3)
    add_lec("SY-DS-A", "DS203", "Probability & Statistical Inference", "T01", 3)
    add_lec("SY-DS-A", "DS204", "Data Wrangling & Visualization", "T07", 3)
    add_prac("SY-DS-A", "DS201", "Data Structures & Algorithms", ["T05", "T07", "T11"], ["python"])
    add_prac("SY-DS-A", "DS202", "Database Management Systems", ["T06", "T08", "T12"], ["db"])

    # SY-DS-B: 12h lectures + 2 parallel practical blocks (4h) = 16h/week
    add_lec("SY-DS-B", "DS201", "Data Structures & Algorithms", "T07", 3)
    add_lec("SY-DS-B", "DS202", "Database Management Systems", "T08", 3)
    add_lec("SY-DS-B", "DS203", "Probability & Statistical Inference", "T03", 3)
    add_lec("SY-DS-B", "DS204", "Data Wrangling & Visualization", "T11", 3)
    add_prac("SY-DS-B", "DS201", "Data Structures & Algorithms", ["T07", "T11", "T02"], ["python"])
    add_prac("SY-DS-B", "DS202", "Database Management Systems", ["T08", "T06", "T14"], ["db"])

    # TY-DS-A: 12h lectures + 2 parallel practical blocks (4h) = 16h/week
    add_lec("TY-DS-A", "DS301", "Machine Learning", "T09", 3)
    add_lec("TY-DS-A", "DS302", "Big Data Analytics", "T10", 3)
    add_lec("TY-DS-A", "DS303", "Optimization Techniques", "T04", 3)
    add_lec("TY-DS-A", "DS304", "Natural Language Processing", "T13", 3)
    add_prac("TY-DS-A", "DS301", "Machine Learning", ["T09", "T13", "T05"], ["ml"])
    add_prac("TY-DS-A", "DS302", "Big Data Analytics", ["T10", "T12", "T08"], ["bigdata"])

    # TY-DS-B: 12h lectures + 2 parallel practical blocks (4h) = 16h/week
    add_lec("TY-DS-B", "DS301", "Machine Learning", "T13", 3)
    add_lec("TY-DS-B", "DS302", "Big Data Analytics", "T12", 3)
    add_lec("TY-DS-B", "DS303", "Optimization Techniques", "T01", 3)
    add_lec("TY-DS-B", "DS304", "Natural Language Processing", "T09", 3)
    add_prac("TY-DS-B", "DS301", "Machine Learning", ["T13", "T09", "T07"], ["ml"])
    add_prac("TY-DS-B", "DS302", "Big Data Analytics", ["T12", "T10", "T14"], ["bigdata"])

    # BTech-DS: 10h lectures (including 1 fixed Capstone Seminar) + 2 parallel practical blocks (4h) = 14h/week
    add_lec("BTech-DS", "DS401", "Deep Learning & Transformers", "T06", 3)
    add_lec("BTech-DS", "DS402", "MLOps & Cloud Deployment", "T14", 3)
    add_lec("BTech-DS", "DS403", "Reinforcement Learning", "T10", 3)
    add_lec(
        "BTech-DS",
        "DS404",
        "Capstone Seminar",
        "T09",
        1,
        fixed=FixedSlotSpec(day=4, start_period=5, room_id="CR-301"),
    )
    add_prac("BTech-DS", "DS401", "Deep Learning & Transformers", ["T06", "T09", "T13"], ["gpu"])
    add_prac("BTech-DS", "DS402", "MLOps & Cloud Deployment", ["T14", "T10", "T12"], ["cloud"])

    return TimetableProblem(
        config=config,
        teachers=teachers,
        rooms=rooms,
        classes=classes,
        batches=batches,
        subjects=subjects,
        teaching_loads=loads,
    )


def build_sample_sql_dump() -> str:
    """Return a MariaDB/MySQL .sql dump string matching the Data Science department schema."""
    p = build_ds_department_problem()
    lines: list[str] = [
        "-- MariaDB dump for College Data Science Department Timetable",
        "CREATE TABLE classes (id VARCHAR(32) PRIMARY KEY, name VARCHAR(128), year_group VARCHAR(32), strength INT, max_daily_hours INT);",
        "CREATE TABLE batches (id VARCHAR(32) PRIMARY KEY, name VARCHAR(128), class_id VARCHAR(32), strength INT);",
        "CREATE TABLE classrooms (id VARCHAR(32) PRIMARY KEY, name VARCHAR(128), capacity INT);",
        "CREATE TABLE laboratories (id VARCHAR(32) PRIMARY KEY, name VARCHAR(128), capacity INT, tags VARCHAR(255));",
        "CREATE TABLE teachers (id VARCHAR(32) PRIMARY KEY, name VARCHAR(128), short_code VARCHAR(16), max_daily_hours INT, max_weekly_hours INT, blocked_slots VARCHAR(255));",
        "CREATE TABLE subjects (code VARCHAR(32) PRIMARY KEY, name VARCHAR(128), max_daily_lectures INT);",
        "CREATE TABLE teaching_loads (id VARCHAR(32) PRIMARY KEY, class_id VARCHAR(32), subject_code VARCHAR(32), subject_name VARCHAR(128), session_type VARCHAR(16), weekly_hours INT, teacher_id VARCHAR(32), batch_id VARCHAR(32), required_room_tags VARCHAR(255), fixed_day INT, fixed_period INT, fixed_room_id VARCHAR(32));",
    ]

    for c in p.classes:
        lines.append(
            f"INSERT INTO classes VALUES ('{c.id}', '{c.name}', '{c.year_group}', {c.strength}, {c.max_daily_hours});"
        )
    for b in p.batches:
        lines.append(
            f"INSERT INTO batches VALUES ('{b.id}', '{b.name}', '{b.class_id}', {b.strength});"
        )
    for r in p.rooms:
        if r.room_type == RoomType.CLASSROOM:
            lines.append(f"INSERT INTO classrooms VALUES ('{r.id}', '{r.name}', {r.capacity});")
        else:
            tags = ",".join(r.tags)
            lines.append(f"INSERT INTO laboratories VALUES ('{r.id}', '{r.name}', {r.capacity}, '{tags}');")
    for t in p.teachers:
        blk = ";".join(f"{ts.day}:{ts.period}" for ts in t.blocked_slots)
        lines.append(
            f"INSERT INTO teachers VALUES ('{t.id}', '{t.name}', '{t.short_code or t.id}', {t.max_daily_hours}, {t.max_weekly_hours}, '{blk}');"
        )
    for s in p.subjects:
        lines.append(f"INSERT INTO subjects VALUES ('{s.code}', '{s.name}', {s.max_daily_lectures});")
    for l in p.teaching_loads:
        bid = f"'{l.batch_id}'" if l.batch_id else "NULL"
        tags = ",".join(l.required_room_tags)
        fday = str(l.fixed_slot.day) if l.fixed_slot else "NULL"
        fper = str(l.fixed_slot.start_period) if l.fixed_slot else "NULL"
        froom = f"'{l.fixed_slot.room_id}'" if (l.fixed_slot and l.fixed_slot.room_id) else "NULL"
        lines.append(
            f"INSERT INTO teaching_loads VALUES ('{l.id}', '{l.class_id}', '{l.subject_code}', '{l.subject_name or l.subject_code}', '{l.session_type.value}', {l.weekly_hours}, '{l.teacher_id}', {bid}, '{tags}', {fday}, {fper}, {froom});"
        )
    return "\n".join(lines)
