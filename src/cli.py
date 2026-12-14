"""CLI bridge allowing Node.js/Express or shell scripts to invoke the Python CSP engine and parsers."""

from __future__ import annotations

import json
import sys

from src.engine.solver import TimetableSolver
from src.engine.verifier import check_pre_solve_feasibility, verify_schedule
from src.ingestion.csv_parser import parse_raw_teaching_load_rows, parse_teaching_load_csv
from src.ingestion.reconciler import reconcile_problem_with_rows
from src.ingestion.sql_parser import parse_sql_database_dump
from src.models import HARD_CONSTRAINTS, ScheduledSession, TimetableProblem
from src.sample_data import build_ds_department_problem, build_sample_sql_dump


def main() -> None:
    if len(sys.argv) < 2:
        print(json.dumps({"error": "Missing command"}))
        sys.exit(1)

    cmd = sys.argv[1]
    raw_input = sys.stdin.read() if not sys.stdin.isatty() else ""
    payload = json.loads(raw_input) if raw_input.strip() else {}

    if cmd == "sample":
        problem = build_ds_department_problem()
        print(
            json.dumps(
                {
                    "problem": problem.model_dump(),
                    "sql_dump": build_sample_sql_dump(),
                    "constraints": [hc.model_dump() for hc in HARD_CONSTRAINTS],
                }
            )
        )
        return

    if cmd == "parse_sql":
        problem = parse_sql_database_dump(payload["sql"])
        print(json.dumps({"problem": problem.model_dump()}))
        return

    if cmd == "parse_spreadsheet":
        raw_rows = parse_raw_teaching_load_rows(payload["content"], format=payload.get("format", "csv"))
        base = (
            TimetableProblem.model_validate(payload["base_problem"])
            if payload.get("base_problem")
            else build_ds_department_problem()
        )
        reconciled = reconcile_problem_with_rows(base, raw_rows, mode=payload.get("mode", "replace"))
        print(
            json.dumps(
                {
                    "raw_rows": raw_rows,
                    "teaching_loads": [l.model_dump() for l in reconciled.teaching_loads],
                    "problem": reconciled.model_dump(),
                }
            )
        )
        return

    if cmd == "reconcile":
        base = (
            TimetableProblem.model_validate(payload["base_problem"])
            if payload.get("base_problem")
            else build_ds_department_problem()
        )
        raw_rows = payload.get("rows") or []
        reconciled = reconcile_problem_with_rows(
            base,
            raw_rows,
            mode=payload.get("mode", "replace"),
            source_hint=str(payload.get("source_hint") or ""),
        )
        print(json.dumps({"problem": reconciled.model_dump()}))
        return

    if cmd == "feasibility":
        problem = TimetableProblem.model_validate(payload["problem"])
        selected = set(payload.get("selected_classes") or [])
        if selected:
            problem = TimetableProblem(
                config=problem.config,
                teachers=problem.teachers,
                rooms=problem.rooms,
                classes=[c for c in problem.classes if c.id in selected],
                batches=[b for b in problem.batches if b.class_id in selected],
                subjects=problem.subjects,
                teaching_loads=[l for l in problem.teaching_loads if l.class_id in selected],
            )
        report = check_pre_solve_feasibility(problem)
        print(json.dumps(report.model_dump()))
        return

    if cmd == "solve":
        problem = TimetableProblem.model_validate(payload["problem"])
        selected = set(payload.get("selected_classes") or [])
        if selected:
            problem = TimetableProblem(
                config=problem.config,
                teachers=problem.teachers,
                rooms=problem.rooms,
                classes=[c for c in problem.classes if c.id in selected],
                batches=[b for b in problem.batches if b.class_id in selected],
                subjects=problem.subjects,
                teaching_loads=[l for l in problem.teaching_loads if l.class_id in selected],
            )
        result = TimetableSolver(problem).solve()
        print(json.dumps(result.model_dump()))
        return

    if cmd == "verify":
        problem = TimetableProblem.model_validate(payload["problem"])
        sessions = [ScheduledSession.model_validate(s) for s in payload["sessions"]]
        report = verify_schedule(problem, sessions)
        print(json.dumps(report.model_dump()))
        return

    print(json.dumps({"error": f"Unknown command '{cmd}'"}))
    sys.exit(1)


if __name__ == "__main__":
    main()
