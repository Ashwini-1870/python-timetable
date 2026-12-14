"""FastAPI backend for the Automated College Timetable Generation System."""

from __future__ import annotations

import asyncio
import io
import threading
import uuid
from typing import Any, Optional

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field

from src.engine.solver import TimetableSolver
from src.engine.verifier import check_pre_solve_feasibility, verify_schedule
from src.ingestion.csv_parser import parse_teaching_load_csv
from src.ingestion.gemini_extractor import extract_teaching_loads_from_document
from src.ingestion.sql_parser import parse_sql_database_dump
from src.models import (
    HARD_CONSTRAINTS,
    FeasibilityReport,
    ScheduledSession,
    SolverStatus,
    TeachingLoadEntry,
    TimetableProblem,
    TimetableResult,
    VerificationReport,
)
from src.sample_data import build_ds_department_problem, build_sample_sql_dump

app = FastAPI(
    title="Automated College Timetable Generation System",
    version="1.0.0",
    description="Deterministic CSP timetable scheduling engine with SQL/CSV/Gemini document ingestion.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# In-memory job registry for cancellation and JSON/Excel exports
_ACTIVE_JOBS: dict[str, threading.Event] = {}
_COMPLETED_RESULTS: dict[str, tuple[TimetableProblem, TimetableResult]] = {}
_JOBS_LOCK = threading.Lock()


class TextIngestRequest(BaseModel):
    content: str
    format: str = "csv"


class SolveRequest(BaseModel):
    problem: TimetableProblem
    job_id: Optional[str] = None
    selected_classes: list[str] = Field(default_factory=list)


class VerifyRequest(BaseModel):
    problem: TimetableProblem
    sessions: list[ScheduledSession]


def _filter_problem_classes(problem: TimetableProblem, selected_classes: list[str]) -> TimetableProblem:
    if not selected_classes:
        return problem
    selected = set(selected_classes)
    return TimetableProblem(
        config=problem.config,
        teachers=problem.teachers,
        rooms=problem.rooms,
        classes=[c for c in problem.classes if c.id in selected],
        batches=[b for b in problem.batches if b.class_id in selected],
        subjects=problem.subjects,
        teaching_loads=[l for l in problem.teaching_loads if l.class_id in selected],
    )


@app.get("/api/health")
def health_check() -> dict[str, Any]:
    return {"status": "ok", "constraints_count": len(HARD_CONSTRAINTS)}


@app.get("/api/constraints")
def list_constraints() -> list[dict[str, str]]:
    return [hc.model_dump() for hc in HARD_CONSTRAINTS]


@app.get("/api/sample-dataset")
def get_sample_dataset() -> dict[str, Any]:
    problem = build_ds_department_problem()
    return {
        "problem": problem.model_dump(),
        "sql_dump": build_sample_sql_dump(),
    }


@app.post("/api/ingest/sql")
async def ingest_sql(
    file: Optional[UploadFile] = File(default=None),
    sql_text: Optional[str] = Form(default=None),
) -> dict[str, Any]:
    if file is not None:
        raw = (await file.read()).decode("utf-8", errors="replace")
    elif sql_text is not None:
        raw = sql_text
    else:
        raise HTTPException(status_code=400, detail="Provide either an .sql file or sql_text.")

    try:
        problem = parse_sql_database_dump(raw)
    except Exception as exc:
        raise HTTPException(status_code=422, detail=f"SQL parse error: {exc}") from exc

    return {"problem": problem.model_dump()}


@app.post("/api/ingest/spreadsheet")
async def ingest_spreadsheet(
    file: Optional[UploadFile] = File(default=None),
    content: Optional[str] = Form(default=None),
    format: Optional[str] = Form(default=None),
) -> dict[str, Any]:
    if file is not None:
        raw = (await file.read()).decode("utf-8", errors="replace")
        inferred_fmt = format or (file.filename.rsplit(".", 1)[-1] if file.filename and "." in file.filename else "csv")
    elif content is not None:
        raw = content
        inferred_fmt = format or "csv"
    else:
        raise HTTPException(status_code=400, detail="Provide either a file or text content.")

    try:
        entries: list[TeachingLoadEntry] = parse_teaching_load_csv(raw, format=inferred_fmt)
    except Exception as exc:
        raise HTTPException(status_code=422, detail=f"Spreadsheet parse error: {exc}") from exc

    return {"teaching_loads": [e.model_dump() for e in entries], "count": len(entries)}


@app.post("/api/ingest/document")
async def ingest_document(file: UploadFile = File(...)) -> dict[str, Any]:
    raw_bytes = await file.read()
    if not raw_bytes:
        raise HTTPException(status_code=400, detail="Uploaded document is empty.")
    mime_type = file.content_type or "application/pdf"
    filename = file.filename or "teaching_load.pdf"

    try:
        extraction, entries = await asyncio.to_thread(
            extract_teaching_loads_from_document,
            raw_bytes,
            mime_type,
            filename,
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Gemini document extraction failed: {exc}") from exc

    return {
        "source_summary": extraction.source_summary,
        "teaching_loads": [e.model_dump() for e in entries],
        "count": len(entries),
    }


class ReconcileRequest(BaseModel):
    base_problem: TimetableProblem
    rows: list[dict[str, Any]]
    mode: str = "replace"


@app.post("/api/ingest/reconcile")
def reconcile_loads_endpoint(req: ReconcileRequest) -> dict[str, Any]:
    from src.ingestion.reconciler import reconcile_problem_with_rows

    reconciled = reconcile_problem_with_rows(req.base_problem, req.rows, mode=req.mode)
    return {"problem": reconciled.model_dump()}


@app.post("/api/timetable/feasibility", response_model=FeasibilityReport)
def check_feasibility(req: SolveRequest) -> FeasibilityReport:
    scoped = _filter_problem_classes(req.problem, req.selected_classes)
    return check_pre_solve_feasibility(scoped)


@app.post("/api/timetable/verify", response_model=VerificationReport)
def verify_timetable_endpoint(req: VerifyRequest) -> VerificationReport:
    return verify_schedule(req.problem, req.sessions)


@app.post("/api/timetable/solve")
async def solve_timetable_endpoint(req: SolveRequest) -> dict[str, Any]:
    job_id = req.job_id or str(uuid.uuid4())
    cancel_event = threading.Event()
    scoped = _filter_problem_classes(req.problem, req.selected_classes)

    with _JOBS_LOCK:
        _ACTIVE_JOBS[job_id] = cancel_event

    try:
        solver = TimetableSolver(scoped, cancel_event=cancel_event)
        result = await asyncio.to_thread(solver.solve)
    finally:
        with _JOBS_LOCK:
            _ACTIVE_JOBS.pop(job_id, None)
            _COMPLETED_RESULTS[job_id] = (scoped, result)

    return {
        "job_id": job_id,
        "result": result.model_dump(),
    }


@app.post("/api/timetable/cancel/{job_id}")
def cancel_solve(job_id: str) -> dict[str, Any]:
    with _JOBS_LOCK:
        ev = _ACTIVE_JOBS.get(job_id)
    if ev is None:
        return {"job_id": job_id, "cancelled": False, "detail": "Job not currently running."}
    ev.set()
    return {"job_id": job_id, "cancelled": True}


@app.get("/api/timetable/{job_id}/export/json")
def export_json(job_id: str) -> JSONResponse:
    with _JOBS_LOCK:
        entry = _COMPLETED_RESULTS.get(job_id)
    if entry is None:
        raise HTTPException(status_code=404, detail=f"Job '{job_id}' not found.")
    _, result = entry
    return JSONResponse(
        content=result.model_dump(),
        headers={"Content-Disposition": f'attachment; filename="timetable_{job_id}.json"'},
    )


@app.get("/api/timetable/{job_id}/export/xlsx")
def export_excel(job_id: str) -> StreamingResponse:
    with _JOBS_LOCK:
        entry = _COMPLETED_RESULTS.get(job_id)
    if entry is None:
        raise HTTPException(status_code=404, detail=f"Job '{job_id}' not found.")
    problem, result = entry
    if result.status != SolverStatus.FEASIBLE:
        raise HTTPException(status_code=400, detail="Only FEASIBLE timetables can be exported to Excel.")

    try:
        from openpyxl import Workbook
        from openpyxl.styles import Alignment, Font, PatternFill
    except ImportError as exc:
        raise HTTPException(status_code=500, detail="openpyxl is required for Excel export.") from exc

    wb = Workbook()
    default_ws = wb.active
    wb.remove(default_ws)

    header_fill = PatternFill(start_color="0F172A", end_color="0F172A", fill_type="solid")
    header_font = Font(color="FFFFFF", bold=True)

    days = problem.config.days
    periods = problem.config.periods_per_day
    labels = problem.config.period_labels

    # Create one sheet per class division
    for cls in problem.classes:
        ws = wb.create_sheet(title=cls.id[:31])
        ws.append(["Period / Day", *days])
        for col_idx in range(1, len(days) + 2):
            cell = ws.cell(row=1, column=col_idx)
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = Alignment(horizontal="center", vertical="center")

        grid: dict[tuple[int, int], list[str]] = {}
        for s in result.sessions:
            if s.class_id != cls.id:
                continue
            tag = f"[{s.batch_id}] " if s.batch_id else ""
            text = f"{tag}{s.subject_code} ({s.teacher_id} · {s.room_id})"
            for off in range(s.duration):
                grid.setdefault((s.day, s.start_period + off), []).append(text)

        for p in range(periods):
            p_label = labels[p] if p < len(labels) else f"Period {p + 1}"
            row_vals = [p_label]
            for d in range(len(days)):
                if p in problem.config.break_periods:
                    row_vals.append("BREAK")
                else:
                    items = grid.get((d, p), [])
                    row_vals.append("\n".join(items) if items else "-")
            ws.append(row_vals)
            for col_idx in range(1, len(days) + 2):
                ws.cell(row=p + 2, column=col_idx).alignment = Alignment(wrap_text=True, vertical="center")

        ws.column_dimensions["A"].width = 20
        for col_idx in range(2, len(days) + 2):
            col_letter = chr(64 + col_idx)
            ws.column_dimensions[col_letter].width = 28

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return StreamingResponse(
        buf,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="timetable_{job_id}.xlsx"'},
    )


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("src.main:app", host="0.0.0.0", port=8000, reload=False)
