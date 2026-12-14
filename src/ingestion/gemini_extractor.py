"""AI-assisted PDF/Image teaching load extractor using official google-genai SDK."""

from __future__ import annotations

import os
import random
import time
from typing import Optional

from src.models import TeachingLoadEntry, TeachingLoadExtractionResult

DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"
FALLBACK_GEMINI_MODEL = "gemini-4-hydrogen"


def _is_transient_gemini_error(exc: Exception) -> bool:
    code = getattr(exc, "code", None) or getattr(exc, "status_code", None)
    if code in {429, 500, 502, 503, 504}:
        return True
    msg = str(exc).lower()
    return any(
        token in msg
        for token in (
            "503",
            "unavailable",
            "high demand",
            "overloaded",
            "429",
            "resource_exhausted",
            "timed out",
            "timeout",
            "temporarily",
            "connection reset",
        )
    )


def extract_teaching_loads_from_document(
    file_bytes: bytes,
    mime_type: str,
    filename: str = "teaching_load.pdf",
    model: str = DEFAULT_GEMINI_MODEL,
    api_key: Optional[str] = None,
) -> tuple[TeachingLoadExtractionResult, list[TeachingLoadEntry]]:
    """Extract raw teaching load rows from a PDF or image using Gemini structured JSON output.

    Note: Gemini is used exclusively for document OCR/extraction, never for scheduling.
    """
    try:
        from google import genai
        from google.genai import types
    except ImportError as exc:  # pragma: no cover
        raise RuntimeError(
            "google-genai package is required for PDF/image extraction. Install with `pip install google-genai`."
        ) from exc

    resolved_key = api_key or os.environ.get("GEMINI_API_KEY")
    if not resolved_key:
        raise RuntimeError("GEMINI_API_KEY environment variable is not set.")

    client = genai.Client(api_key=resolved_key, http_options={"timeout": 20000})

    prompt = (
        "Extract every college teaching load row from the attached timetable / workload document "
        f"('{filename}'). Follow these exact rules:\n"
        "1. Skip summary/footer total rows (e.g., 'Total Load', 'Grand Total').\n"
        "2. When Faculty Name or Sr. No. cells span multiple vertically merged rows, carry forward that faculty member's "
        "teacher_name and short teacher_id onto every subject row in that merged block.\n"
        "3. If a subject row has BOTH Theory/Tutorial (TH/L/TUT) load AND Practical/Lab (PR/P/Lab) load, emit TWO separate entries: "
        "one with session_type='LECTURE' (weekly_hours=TH+TUT hours) and one with session_type='PRACTICAL' (weekly_hours=PR hours). Omit 0-hour components.\n"
        "4. Preserve the document's actual department and division names cleanly (e.g., FY-DS, SY-DS-A, TE-CSE-A, SE-IT-B, BTech-AIDS). "
        "If a subject spans multiple divisions (e.g., 'SY A & B', 'TE-CSE A & B'), split into separate rows dividing weekly_hours evenly.\n"
        "5. For PRACTICAL entries, omit batch_id (null) unless explicit batch IDs like B1/B2/B3 are printed on that row.\n"
        "6. Leave required_room_tags as [] unless a specialized hardware/software lab requirement is explicitly written.\n"
        "Return strictly valid JSON matching the schema."
    )

    doc_part = types.Part.from_bytes(data=file_bytes, mime_type=mime_type)
    config = types.GenerateContentConfig(
        system_instruction=(
            "You are a precise academic workload extraction parser. "
            "Do not invent rows or schedule time slots; extract only the teaching load rows present."
        ),
        response_mime_type="application/json",
        response_schema=TeachingLoadExtractionResult,
    )

    model_candidates: list[tuple[str, int]] = [(model, 3)]
    if model != FALLBACK_GEMINI_MODEL:
        model_candidates.append((FALLBACK_GEMINI_MODEL, 1))

    response = None
    last_exc: Optional[Exception] = None
    for candidate_model, max_attempts in model_candidates:
        for attempt in range(1, max_attempts + 1):
            try:
                response = client.models.generate_content(
                    model=candidate_model,
                    contents=[doc_part, prompt],
                    config=config,
                )
                break
            except Exception as exc:
                last_exc = exc
                if not _is_transient_gemini_error(exc):
                    raise
                if attempt < max_attempts:
                    delay = 0.65 * (2 ** (attempt - 1)) + random.uniform(0.0, 0.25)
                    time.sleep(delay)
        if response is not None:
            break

    if response is None:
        assert last_exc is not None
        if _is_transient_gemini_error(last_exc):
            raise RuntimeError(
                "Document extraction AI models are temporarily experiencing high demand (503). "
                "Automatic retries across primary and fallback models failed — please wait a few seconds and try again."
            ) from last_exc
        raise last_exc

    raw_text = (response.text or "").strip()
    if not raw_text:
        raise RuntimeError("Gemini returned an empty extraction response.")

    extraction = (
        TeachingLoadExtractionResult.model_validate_json(raw_text)
        if hasattr(TeachingLoadExtractionResult, "model_validate_json")
        else TeachingLoadExtractionResult.model_validate(__import__("json").loads(raw_text))
    )

    from src.ingestion.reconciler import reconcile_problem_with_rows
    from src.models import TimetableProblem

    reconciled = reconcile_problem_with_rows(
        TimetableProblem(),
        [r.model_dump() for r in extraction.rows],
        mode="replace",
        source_hint=f"{filename} {extraction.source_summary}",
    )
    return extraction, reconciled.teaching_loads
