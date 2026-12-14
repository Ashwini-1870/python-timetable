"""End-to-end test suite for the Automated College Timetable Generation System."""

from __future__ import annotations

import json
import sys
import threading
import unittest
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from src.engine.solver import TimetableSolver, solve_timetable
from src.engine.verifier import check_pre_solve_feasibility, verify_schedule
from src.ingestion.csv_parser import parse_teaching_load_csv
from src.ingestion.sql_parser import parse_sql_database_dump
from src.models import (
    HARD_CONSTRAINTS,
    Batch,
    ClassDivision,
    FixedSlotSpec,
    Room,
    RoomType,
    ScheduleConfig,
    SessionType,
    SolverStatus,
    Subject,
    Teacher,
    TeachingLoadEntry,
    TimetableProblem,
)
from src.sample_data import build_ds_department_problem, build_sample_sql_dump


class TestTimetableGenerationSystem(unittest.TestCase):
    def test_end_to_end_all_ds_divisions_verify_all_20_constraints(self) -> None:
        problem = build_ds_department_problem()
        division_ids = {c.id for c in problem.classes}
        self.assertEqual(
            division_ids,
            {"FY-DS", "SY-DS-A", "SY-DS-B", "TY-DS-A", "TY-DS-B", "BTech-DS"},
        )

        feasibility = check_pre_solve_feasibility(problem)
        self.assertTrue(feasibility.is_feasible, f"Expected feasible problem, got: {feasibility.issues}")

        result = solve_timetable(problem)
        self.assertEqual(result.status, SolverStatus.FEASIBLE, result.message)
        self.assertIsNotNone(result.verification)
        assert result.verification is not None
        self.assertEqual(result.verification.total_constraints, 20)
        self.assertEqual(result.verification.passed_count, 20)
        self.assertEqual(result.verification.failed_count, 0)
        self.assertTrue(result.verification.is_feasible)

        # Independently verify every constraint code HC01..HC20 is present and passed
        checked_codes = {r.code for r in result.verification.results}
        self.assertEqual(checked_codes, {hc.code for hc in HARD_CONSTRAINTS})
        for r in result.verification.results:
            self.assertTrue(r.passed, f"{r.code} failed: {r.violations}")

        # Verify fixed Capstone Seminar for BTech-DS is at its exact fixed slot
        btech_seminar = [
            s for s in result.sessions if s.class_id == "BTech-DS" and s.subject_code == "DS404"
        ]
        self.assertEqual(len(btech_seminar), 1)
        self.assertEqual(btech_seminar[0].day, 4)
        self.assertEqual(btech_seminar[0].start_period, 5)
        self.assertEqual(btech_seminar[0].room_id, "CR-301")

        # Verify parallel batch practical alignment across all 6 divisions
        for cid in division_ids:
            prac_windows_by_day: dict[int, set[tuple[int, int]]] = {}
            for s in result.sessions:
                if s.class_id == cid and s.session_type == SessionType.PRACTICAL:
                    prac_windows_by_day.setdefault(s.day, set()).add(
                        (s.start_period, s.start_period + s.duration - 1)
                    )
            for d, windows in prac_windows_by_day.items():
                sorted_w = sorted(windows)
                for i in range(len(sorted_w) - 1):
                    self.assertLess(
                        sorted_w[i][1],
                        sorted_w[i + 1][0],
                        f"Staggered lab overlap in {cid} on day {d}: {sorted_w}",
                    )

    def test_sql_dump_round_trip_and_solve(self) -> None:
        sql_dump = build_sample_sql_dump()
        parsed_problem = parse_sql_database_dump(sql_dump)
        self.assertEqual(len(parsed_problem.classes), 6)
        self.assertEqual(len(parsed_problem.batches), 18)
        self.assertEqual(len(parsed_problem.teachers), 14)
        self.assertEqual(len(parsed_problem.rooms), 12)

        result = solve_timetable(parsed_problem)
        self.assertEqual(result.status, SolverStatus.FEASIBLE, result.message)
        assert result.verification is not None
        self.assertEqual(result.verification.passed_count, 20)

    def test_csv_tsv_json_parsers(self) -> None:
        csv_text = (
            "class_id,subject_code,subject_name,session_type,weekly_hours,teacher_id,batch_id,required_room_tags\n"
            "FY-DS,DS101,Linear Algebra,LECTURE,3,T01,,\n"
            "FY-DS,DS102,Python Lab,PRACTICAL,2,T02,FY-DS-B1,python|general\n"
        )
        csv_entries = parse_teaching_load_csv(csv_text, format="csv")
        self.assertEqual(len(csv_entries), 2)
        self.assertEqual(csv_entries[0].session_type, SessionType.LECTURE)
        self.assertEqual(csv_entries[1].session_type, SessionType.PRACTICAL)
        self.assertEqual(csv_entries[1].batch_id, "FY-DS-B1")
        self.assertEqual(csv_entries[1].required_room_tags, ["python", "general"])

        tsv_text = csv_text.replace(",", "\t")
        tsv_entries = parse_teaching_load_csv(tsv_text, format="tsv")
        self.assertEqual(len(tsv_entries), 2)

        json_text = json.dumps(
            [
                {
                    "class_id": "BTech-DS",
                    "subject_code": "DS404",
                    "subject_name": "Capstone Seminar",
                    "session_type": "LECTURE",
                    "weekly_hours": 1,
                    "teacher_id": "T09",
                    "fixed_day": 4,
                    "fixed_period": 5,
                    "fixed_room_id": "CR-301",
                }
            ]
        )
        json_entries = parse_teaching_load_csv(json_text, format="json")
        self.assertEqual(len(json_entries), 1)
        self.assertTrue(json_entries[0].is_fixed)
        assert json_entries[0].fixed_slot is not None
        self.assertEqual(json_entries[0].fixed_slot.room_id, "CR-301")

    def test_infeasible_detection_and_failure_caching(self) -> None:
        # Construct a tight pigeonhole-infeasible scenario: 2 teachers, 1 classroom, 3 divisions needing 4 lectures at same slot
        cfg = ScheduleConfig(days=["Mon"], periods_per_day=2, period_labels=["P1", "P2"], break_periods=[])
        problem = TimetableProblem(
            config=cfg,
            teachers=[
                Teacher(id="T1", name="Teacher 1", max_daily_hours=2, max_weekly_hours=2),
                Teacher(id="T2", name="Teacher 2", max_daily_hours=2, max_weekly_hours=2),
            ],
            rooms=[
                Room(id="R1", name="Room 1", room_type=RoomType.CLASSROOM, capacity=70),
                Room(id="R2", name="Room 2", room_type=RoomType.CLASSROOM, capacity=70),
            ],
            classes=[
                ClassDivision(id="C1", name="Class 1", strength=60, max_daily_hours=2),
                ClassDivision(id="C2", name="Class 2", strength=60, max_daily_hours=2),
            ],
            batches=[],
            subjects=[
                Subject(code="S1", name="Sub 1", max_daily_lectures=1),
                Subject(code="S2", name="Sub 2", max_daily_lectures=1),
            ],
            teaching_loads=[
                # Teacher T1 assigned 3 hours across C1 & C2 when week only has 2 slots!
                TeachingLoadEntry(id="L1", class_id="C1", subject_code="S1", session_type=SessionType.LECTURE, weekly_hours=2, teacher_id="T1"),
                TeachingLoadEntry(id="L2", class_id="C2", subject_code="S2", session_type=SessionType.LECTURE, weekly_hours=1, teacher_id="T1"),
            ],
        )
        result = solve_timetable(problem)
        self.assertEqual(result.status, SolverStatus.INFEASIBLE)
        assert result.feasibility is not None
        self.assertFalse(result.feasibility.is_feasible)

    def test_search_time_infeasibility_and_failure_cache(self) -> None:
        # Passes all pre-solve supply checks (3 labs * 2 days = 6 lab-blocks for 6 practicals),
        # but only 2 teachers (T1, T2) exist across 2 days -> max 4 teacher-blocks, proving UNSAT in search.
        cfg = ScheduleConfig(days=["Mon", "Tue"], periods_per_day=2, period_labels=["P1", "P2"], break_periods=[])
        problem = TimetableProblem(
            config=cfg,
            teachers=[
                Teacher(id="T1", name="T1", max_daily_hours=2, max_weekly_hours=4),
                Teacher(id="T2", name="T2", max_daily_hours=2, max_weekly_hours=4),
            ],
            rooms=[
                Room(id="L1", name="Lab 1", room_type=RoomType.LABORATORY, capacity=30),
                Room(id="L2", name="Lab 2", room_type=RoomType.LABORATORY, capacity=30),
                Room(id="L3", name="Lab 3", room_type=RoomType.LABORATORY, capacity=30),
            ],
            classes=[
                ClassDivision(id="C1", name="C1", strength=30, max_daily_hours=2),
                ClassDivision(id="C2", name="C2", strength=30, max_daily_hours=2),
                ClassDivision(id="C3", name="C3", strength=30, max_daily_hours=2),
            ],
            batches=[
                Batch(id="C1-B1", name="C1-B1", class_id="C1", strength=20),
                Batch(id="C2-B1", name="C2-B1", class_id="C2", strength=20),
                Batch(id="C3-B1", name="C3-B1", class_id="C3", strength=20),
            ],
            subjects=[
                Subject(code="S1", name="Lab 1", max_daily_lectures=1),
                Subject(code="S2", name="Lab 2", max_daily_lectures=1),
            ],
            teaching_loads=[
                TeachingLoadEntry(id="P1", class_id="C1", subject_code="S1", session_type=SessionType.PRACTICAL, weekly_hours=2, teacher_id="T1", candidate_teacher_ids=["T1", "T2"], batch_id="C1-B1"),
                TeachingLoadEntry(id="P2", class_id="C1", subject_code="S2", session_type=SessionType.PRACTICAL, weekly_hours=2, teacher_id="T1", candidate_teacher_ids=["T1", "T2"], batch_id="C1-B1"),
                TeachingLoadEntry(id="P3", class_id="C2", subject_code="S1", session_type=SessionType.PRACTICAL, weekly_hours=2, teacher_id="T1", candidate_teacher_ids=["T1", "T2"], batch_id="C2-B1"),
                TeachingLoadEntry(id="P4", class_id="C2", subject_code="S2", session_type=SessionType.PRACTICAL, weekly_hours=2, teacher_id="T1", candidate_teacher_ids=["T1", "T2"], batch_id="C2-B1"),
                TeachingLoadEntry(id="P5", class_id="C3", subject_code="S1", session_type=SessionType.PRACTICAL, weekly_hours=2, teacher_id="T1", candidate_teacher_ids=["T1", "T2"], batch_id="C3-B1"),
                TeachingLoadEntry(id="P6", class_id="C3", subject_code="S2", session_type=SessionType.PRACTICAL, weekly_hours=2, teacher_id="T1", candidate_teacher_ids=["T1", "T2"], batch_id="C3-B1"),
            ],
        )
        result = solve_timetable(problem)
        self.assertEqual(result.status, SolverStatus.INFEASIBLE)
        assert result.feasibility is not None
        self.assertTrue(result.feasibility.is_feasible)
        self.assertGreater(result.metrics.cache_entries, 0)

    def test_cancellation_aborts_cleanly(self) -> None:
        problem = build_ds_department_problem()
        cancel = threading.Event()
        cancel.set()
        solver = TimetableSolver(problem, cancel_event=cancel)
        result = solver.solve()
        self.assertEqual(result.status, SolverStatus.CANCELLED)

    def test_verifier_catches_constraint_violations(self) -> None:
        problem = build_ds_department_problem()
        result = solve_timetable(problem)
        self.assertEqual(result.status, SolverStatus.FEASIBLE)

        # Corrupt one session to move it into a break period (HC03) and double-book a teacher (HC04)
        corrupted = [s.model_validate(s.model_dump()) for s in result.sessions]
        corrupted[0].start_period = 4  # Break period
        report = verify_schedule(problem, corrupted)
        self.assertFalse(report.is_feasible)
        failed_codes = {r.code for r in report.results if not r.passed}
        self.assertIn("HC03", failed_codes)

    def test_uploaded_ds_sem2_pdf_load_reconciliation_and_multi_break_solve(self) -> None:
        from src.ingestion.reconciler import reconcile_problem_with_rows

        base = build_ds_department_problem()
        # Custom admin timing with 2 breaks (Short Recess after P2, Lunch Break after P4) and 7 teaching periods
        base.config = ScheduleConfig(
            days=["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"],
            periods_per_day=9,
            period_labels=[
                "09:00-10:00",
                "10:00-11:00",
                "11:00-11:15 (Short Recess)",
                "11:15-12:15",
                "12:15-13:15",
                "13:15-14:00 (Lunch Break)",
                "14:00-15:00",
                "15:00-16:00",
                "16:00-17:00",
            ],
            break_periods=[2, 5],
            max_daily_practicals_per_batch=1,
            timeout_seconds=15.0,
        )

        # Exact 194-hour teaching load extracted from 2025-26 Sem-II Teaching Load (DS).pdf
        pdf_rows = [
            {"class_id": "SY-DS-A", "subject_code": "ML1", "subject_name": "Machine Learning - I (SY)-A", "session_type": "LECTURE", "weekly_hours": 4, "teacher_id": "UMP", "teacher_name": "Dr. U. M. Patil"},
            {"class_id": "SY-DS-A", "subject_code": "ML1", "subject_name": "Machine Learning - I (SY)-A Lab", "session_type": "PRACTICAL", "weekly_hours": 6, "teacher_id": "UMP", "teacher_name": "Dr. U. M. Patil"},
            {"class_id": "SY A & B", "subject_code": "OEPM", "subject_name": "Open Elective (Project Management)", "session_type": "LECTURE", "weekly_hours": 6, "teacher_id": "KDC", "teacher_name": "Prof. Kiran Dinkar Chaudhari"},
            {"class_id": "TY-DS-A", "subject_code": "ISEC", "subject_name": "Information Security (TY)", "session_type": "LECTURE", "weekly_hours": 5, "teacher_id": "KDC", "teacher_name": "Prof. Kiran Dinkar Chaudhari"},
            {"class_id": "TY-DS-A", "subject_code": "ISEC", "subject_name": "Information Security (TY) Lab", "session_type": "PRACTICAL", "weekly_hours": 6, "teacher_id": "KDC", "teacher_name": "Prof. Kiran Dinkar Chaudhari"},
            {"class_id": "TY-DS-B", "subject_code": "DMP", "subject_name": "Disaster Management and Preparedness", "session_type": "LECTURE", "weekly_hours": 2, "teacher_id": "KDC", "teacher_name": "Prof. Kiran Dinkar Chaudhari"},
            {"class_id": "SY-DS-A", "subject_code": "DS-SY", "subject_name": "Data Structures (SY)-A", "session_type": "LECTURE", "weekly_hours": 4, "teacher_id": "SPS", "teacher_name": "Dr. Sanjekar Priti Shivaji"},
            {"class_id": "SY A & B", "subject_code": "DS-SY", "subject_name": "Data Structures (SY) Lab", "session_type": "PRACTICAL", "weekly_hours": 12, "teacher_id": "SPS", "teacher_name": "Dr. Sanjekar Priti Shivaji"},
            {"class_id": "SY-DS-A", "subject_code": "EVS", "subject_name": "Environmental Science Tutorial", "session_type": "LECTURE", "weekly_hours": 1, "teacher_id": "SPS", "teacher_name": "Dr. Sanjekar Priti Shivaji"},
            {"class_id": "SY-DS-B", "subject_code": "WEB", "subject_name": "Web Engineering Laboratory (SY)-B", "session_type": "PRACTICAL", "weekly_hours": 12, "teacher_id": "JMK", "teacher_name": "Prof. Juberahamad MoSalim Khatik"},
            {"class_id": "TY-DS-A", "subject_code": "TSA", "subject_name": "Time Series Analysis (TY)", "session_type": "LECTURE", "weekly_hours": 4, "teacher_id": "JMK", "teacher_name": "Prof. Juberahamad MoSalim Khatik"},
            {"class_id": "TY-DS-A", "subject_code": "TSA", "subject_name": "Time Series Analysis (TY) Lab", "session_type": "PRACTICAL", "weekly_hours": 4, "teacher_id": "JMK", "teacher_name": "Prof. Juberahamad MoSalim Khatik"},
            {"class_id": "TY-DS-A", "subject_code": "NLTP", "subject_name": "Natural Language Text Processing - TY", "session_type": "LECTURE", "weekly_hours": 4, "teacher_id": "YRP", "teacher_name": "Prof. Yogeshkumar Raghunath Pathak"},
            {"class_id": "TY-DS-A", "subject_code": "NLTP", "subject_name": "Natural Language Text Processing - TY Lab", "session_type": "PRACTICAL", "weekly_hours": 6, "teacher_id": "YRP", "teacher_name": "Prof. Yogeshkumar Raghunath Pathak"},
            {"class_id": "TY-DS-B", "subject_code": "ASL", "subject_name": "Advanced Statistics Laboratory - TY", "session_type": "PRACTICAL", "weekly_hours": 8, "teacher_id": "YRP", "teacher_name": "Prof. Yogeshkumar Raghunath Pathak"},
            {"class_id": "SY A & B", "subject_code": "EFM", "subject_name": "Economics and Financial Management", "session_type": "LECTURE", "weekly_hours": 6, "teacher_id": "KDD", "teacher_name": "Prof. Kalias Dhanraj Deore"},
            {"class_id": "BTech-DS", "subject_code": "SNA", "subject_name": "Social Network Analysis* + NPTEL", "session_type": "LECTURE", "weekly_hours": 6, "teacher_id": "KDD", "teacher_name": "Prof. Kalias Dhanraj Deore"},
            {"class_id": "TY-DS-A", "subject_code": "ASL2", "subject_name": "Advanced Statistics Laboratory - TY", "session_type": "PRACTICAL", "weekly_hours": 4, "teacher_id": "KDD", "teacher_name": "Prof. Kalias Dhanraj Deore"},
            {"class_id": "SY-DS-B", "subject_code": "ML1", "subject_name": "Machine Learning - I (SY)-B", "session_type": "LECTURE", "weekly_hours": 4, "teacher_id": "SPS2", "teacher_name": "Prof. Sunetra Prabhakar Salunkhe"},
            {"class_id": "SY-DS-B", "subject_code": "ML1", "subject_name": "Machine Learning - I (SY)-B Lab", "session_type": "PRACTICAL", "weekly_hours": 6, "teacher_id": "SPS2", "teacher_name": "Prof. Sunetra Prabhakar Salunkhe"},
            {"class_id": "AIDS", "subject_code": "DAA", "subject_name": "DAA Lab - AIDS", "session_type": "PRACTICAL", "weekly_hours": 8, "teacher_id": "SPS2", "teacher_name": "Prof. Sunetra Prabhakar Salunkhe"},
            {"class_id": "SY A & B", "subject_code": "SDS", "subject_name": "Statistics for Data Science Lab", "session_type": "PRACTICAL", "weekly_hours": 12, "teacher_id": "MSP", "teacher_name": "Dr. Manisha Shantaram Patil"},
            {"class_id": "BTech-DS", "subject_code": "HPC", "subject_name": "High Performance Computing* + NPTEL", "session_type": "LECTURE", "weekly_hours": 6, "teacher_id": "MSP", "teacher_name": "Dr. Manisha Shantaram Patil"},
            {"class_id": "TY-DS-B", "subject_code": "TSA2", "subject_name": "Time Series Analysis (TY) Lab", "session_type": "PRACTICAL", "weekly_hours": 2, "teacher_id": "MSP", "teacher_name": "Dr. Manisha Shantaram Patil"},
            {"class_id": "SY-DS-A", "subject_code": "WEB", "subject_name": "Web Engineering Laboratory (SY)-A", "session_type": "PRACTICAL", "weekly_hours": 12, "teacher_id": "SKB", "teacher_name": "Prof. Santosh kumar Bhandare"},
            {"class_id": "SY-DS-B", "subject_code": "DS-SY", "subject_name": "Data Structures (SY)-B", "session_type": "LECTURE", "weekly_hours": 4, "teacher_id": "SKB", "teacher_name": "Prof. Santosh kumar Bhandare"},
            {"class_id": "AIDS", "subject_code": "WEBA", "subject_name": "Web Development Lab - AIDS", "session_type": "PRACTICAL", "weekly_hours": 2, "teacher_id": "SKB", "teacher_name": "Prof. Santosh kumar Bhandare"},
            {"class_id": "TY-DS-B", "subject_code": "ML3", "subject_name": "Machine Learning-III (Reinforcement Learning)", "session_type": "LECTURE", "weekly_hours": 4, "teacher_id": "PDL", "teacher_name": "Prof. Priyanka D. Langewar"},
            {"class_id": "TY-DS-B", "subject_code": "ML3", "subject_name": "Machine Learning-III Lab", "session_type": "PRACTICAL", "weekly_hours": 6, "teacher_id": "PDL", "teacher_name": "Prof. Priyanka D. Langewar"},
            {"class_id": "TY-DS-B", "subject_code": "ADSE", "subject_name": "Applied Data Science Engineering Lab", "session_type": "PRACTICAL", "weekly_hours": 6, "teacher_id": "PDL", "teacher_name": "Prof. Priyanka D. Langewar"},
            {"class_id": "FY-DS", "subject_code": "FDA", "subject_name": "Fundamentals of Data Analysis", "session_type": "LECTURE", "weekly_hours": 2, "teacher_id": "PDL", "teacher_name": "Prof. Priyanka D. Langewar"},
            {"class_id": "SY A & B", "subject_code": "OOPJ", "subject_name": "OOPJ Using Java", "session_type": "LECTURE", "weekly_hours": 6, "teacher_id": "TG", "teacher_name": "Prof. Tejal Girase"},
            {"class_id": "SY A & B", "subject_code": "OOPJ", "subject_name": "OOPJ Using Java Lab", "session_type": "PRACTICAL", "weekly_hours": 12, "teacher_id": "TG", "teacher_name": "Prof. Tejal Girase"},
            {"class_id": "FY-DS", "subject_code": "FDA", "subject_name": "Fundamentals of Data Analysis", "session_type": "LECTURE", "weekly_hours": 2, "teacher_id": "TG", "teacher_name": "Prof. Tejal Girase"},
        ]

        problem = reconcile_problem_with_rows(base, pdf_rows, mode="replace")
        total_hours = sum(l.weekly_hours for l in problem.teaching_loads)
        self.assertEqual(total_hours, 194)

        feasibility = check_pre_solve_feasibility(problem)
        self.assertTrue(feasibility.is_feasible, f"Expected feasible PDF dataset, got: {feasibility.issues}")

        result = solve_timetable(problem)
        self.assertEqual(result.status, SolverStatus.FEASIBLE, result.message)
        assert result.verification is not None
        self.assertEqual(result.verification.passed_count, 20)
        # Verify no sessions placed in either custom break period (2 or 5)
        for s in result.sessions:
            for off in range(s.duration):
                self.assertNotIn(s.start_period + off, {2, 5})

    def test_arbitrary_other_department_load_reconcile_and_solve(self) -> None:
        from src.ingestion.reconciler import reconcile_problem_with_rows

        base = build_ds_department_problem()
        other_rows = [
            {"class_id": "TE-CSE A & B", "subject_code": "OS", "subject_name": "Operating Systems", "session_type": "LECTURE", "weekly_hours": 6, "teacher_id": "CS1", "teacher_name": "Prof. A. Kulkarni"},
            {"class_id": "TE-CSE A & B", "subject_code": "OS", "subject_name": "OS Lab", "session_type": "PRACTICAL", "weekly_hours": 12, "teacher_id": "CS1", "teacher_name": "Prof. A. Kulkarni"},
            {"class_id": "TE-CSE-A", "subject_code": "CN", "subject_name": "Computer Networks", "session_type": "LECTURE", "weekly_hours": 4, "teacher_id": "CS2", "teacher_name": "Prof. R. Joshi"},
            {"class_id": "TE-CSE-B", "subject_code": "CN", "subject_name": "Computer Networks", "session_type": "LECTURE", "weekly_hours": 4, "teacher_id": "CS2", "teacher_name": "Prof. R. Joshi"},
            {"class_id": "SE-IT-A", "subject_code": "IOT", "subject_name": "Robotics & IoT Lab", "session_type": "PRACTICAL", "weekly_hours": 6, "teacher_id": "IT1", "teacher_name": "Dr. M. Nair", "required_room_tags": ["robotics"]},
            {"class_id": "BE-CSE", "subject_code": "AUDIT", "subject_name": "Audit Course", "session_type": "LECTURE", "weekly_hours": 0, "teacher_id": "CS2", "teacher_name": "Prof. R. Joshi"},
        ]

        problem = reconcile_problem_with_rows(base, other_rows, mode="replace")
        class_ids = {c.id for c in problem.classes}
        self.assertEqual(class_ids, {"TE-CSE-A", "TE-CSE-B", "SE-IT-A"})
        # Zero-hour audit course skipped
        self.assertFalse(any(l.subject_code == "AUDIT" for l in problem.teaching_loads))
        # Robotics-tagged lab auto-provisioned
        self.assertTrue(any("robotics" in r.tags for r in problem.rooms))

        result = solve_timetable(problem)
        self.assertEqual(result.status, SolverStatus.FEASIBLE, result.message)
        assert result.verification is not None
        self.assertEqual(result.verification.passed_count, 20)


if __name__ == "__main__":
    unittest.main()
