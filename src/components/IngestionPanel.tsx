import { useState, type ChangeEvent } from "react";
import { FileSpreadsheet, FileText, Database, RotateCw } from "lucide-react";
import type { TeachingLoadEntry, TimetableProblem } from "../types/timetable";

interface IngestionPanelProps {
  problem: TimetableProblem;
  sampleSql: string;
  onApplyProblem: (
    nextProblem: TimetableProblem,
    notice: string,
    andSolve: boolean,
    sourceLabel?: string
  ) => void;
}

interface PendingDocumentPayload {
  base64: string;
  mimeType: string;
  filename: string;
}

export function IngestionPanel({
  problem,
  sampleSql,
  onApplyProblem,
}: IngestionPanelProps) {
  const [importMode, setImportMode] = useState<"replace" | "merge">("replace");
  const [autoGenerate, setAutoGenerate] = useState<boolean>(true);
  const [sqlText, setSqlText] = useState<string>(sampleSql);
  const [csvText, setCsvText] = useState<string>(
    "class_id,subject_code,subject_name,session_type,weekly_hours,teacher_id,batch_id,required_room_tags\n" +
      "FY-DS,DS101,Linear Algebra & Calculus,LECTURE,3,T01,,\n" +
      "FY-DS,DS102,Python Programming Lab,PRACTICAL,2,T02,FY-DS-B1,python"
  );
  const [csvFormat, setCsvFormat] = useState<"csv" | "tsv" | "json">("csv");
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [isBusy, setIsBusy] = useState<boolean>(false);
  const [reconciledPreview, setReconciledPreview] = useState<TimetableProblem | null>(null);
  const [lastDocument, setLastDocument] = useState<PendingDocumentPayload | null>(null);

  async function handleParseSql(textOverride?: string, sourceName = "SQL Dump") {
    setIsBusy(true);
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      const res = await fetch("/api/ingest/sql", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ sql_text: textOverride ?? sqlText }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || "SQL parsing failed");
      const parsed = data.problem as TimetableProblem;
      setReconciledPreview(parsed);
      onApplyProblem(
        parsed,
        `Imported SQL dump: ${parsed.classes.length} divisions, ${parsed.teachers.length} faculty, ${parsed.teaching_loads.length} load entries.`,
        true,
        sourceName
      );
      setStatusMsg(
        `Parsed ${parsed.classes.length} divisions, ${parsed.batches.length} batches, ${parsed.rooms.length} rooms, and ${parsed.teaching_loads.length} teaching loads.`
      );
    } catch (err) {
      setErrorMsg((err as Error).message);
    } finally {
      setIsBusy(false);
    }
  }

  async function handleSqlFileUpload(e: ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    const text = await file.text();
    e.target.value = "";
    setSqlText(text);
    await handleParseSql(text, `SQL: ${file.name}`);
  }

  async function handleParseSpreadsheet(
    contentOverride?: string,
    fmtOverride?: "csv" | "tsv" | "json",
    triggerAutoSolve = autoGenerate,
    sourceName?: string
  ) {
    setIsBusy(true);
    setErrorMsg(null);
    setStatusMsg(null);
    const fmt = fmtOverride ?? csvFormat;
    try {
      const res = await fetch("/api/ingest/spreadsheet", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          content: contentOverride ?? csvText,
          format: fmt,
          mode: importMode,
          base_problem: problem,
        }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || "Spreadsheet parsing failed");
      const reconciled = data.problem as TimetableProblem;
      setReconciledPreview(reconciled);
      const notice = `Loaded ${reconciled.teaching_loads.length} load entries across ${reconciled.classes.length} divisions and ${reconciled.teachers.length} faculty.`;
      setStatusMsg(notice);
      if (triggerAutoSolve) {
        onApplyProblem(
          reconciled,
          `${notice} Generating timetable...`,
          true,
          sourceName || `${fmt.toUpperCase()} Import`
        );
      }
    } catch (err) {
      setErrorMsg((err as Error).message);
    } finally {
      setIsBusy(false);
    }
  }

  async function handleSpreadsheetUpload(e: ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    const ext = file.name.split(".").pop()?.toLowerCase();
    const detected: "csv" | "tsv" | "json" =
      ext === "tsv" ? "tsv" : ext === "json" ? "json" : "csv";
    setCsvFormat(detected);
    const text = await file.text();
    e.target.value = "";
    setCsvText(text);
    await handleParseSpreadsheet(text, detected, autoGenerate, `${detected.toUpperCase()}: ${file.name}`);
  }

  async function extractDocumentPayload(payload: PendingDocumentPayload) {
    setIsBusy(true);
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      const res = await fetch("/api/ingest/document", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          base64: payload.base64,
          mimeType: payload.mimeType,
          filename: payload.filename,
          mode: importMode,
          base_problem: problem,
        }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || "Document extraction failed");
      const reconciled = data.problem as TimetableProblem;
      setReconciledPreview(reconciled);
      setLastDocument(null);
      const notice = `Extracted & reconciled ${reconciled.teaching_loads.length} load entries across ${reconciled.classes.length} divisions and ${reconciled.teachers.length} faculty from ${payload.filename}.`;
      setStatusMsg(notice);
      if (autoGenerate) {
        onApplyProblem(
          reconciled,
          `${notice} Generating timetable...`,
          true,
          `Document: ${payload.filename}`
        );
      }
    } catch (err) {
      setErrorMsg((err as Error).message);
    } finally {
      setIsBusy(false);
    }
  }

  async function handleDocumentUpload(e: ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    const arrayBuf = await file.arrayBuffer();
    e.target.value = "";
    const bytes = new Uint8Array(arrayBuf);
    let binary = "";
    for (let i = 0; i < bytes.length; i++) {
      binary += String.fromCharCode(bytes[i]);
    }
    const payload: PendingDocumentPayload = {
      base64: btoa(binary),
      mimeType: file.type || "application/pdf",
      filename: file.name,
    };
    setLastDocument(payload);
    await extractDocumentPayload(payload);
  }

  const previewLoads: TeachingLoadEntry[] = reconciledPreview?.teaching_loads ?? [];

  return (
    <div className="space-y-6">
      {errorMsg && (
        <div className="bg-rose-50 border border-rose-200 rounded-lg px-4 py-3 text-sm text-rose-800 flex flex-wrap items-center justify-between gap-3">
          <div>
            <span className="font-semibold">Ingestion Error: </span>
            {errorMsg}
          </div>
          {lastDocument && (
            <button
              type="button"
              disabled={isBusy}
              onClick={() => extractDocumentPayload(lastDocument)}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium text-rose-900 bg-white border border-rose-300 rounded-md hover:bg-rose-100 disabled:opacity-50 transition-colors shrink-0"
            >
              <RotateCw className="w-3.5 h-3.5" />
              {isBusy ? "Retrying..." : `Retry ${lastDocument.filename}`}
            </button>
          )}
        </div>
      )}
      {statusMsg && (
        <div className="bg-emerald-50 border border-emerald-200 rounded-lg px-4 py-3 text-sm text-emerald-800">
          <span className="font-semibold">Ingestion Ready: </span>
          {statusMsg}
        </div>
      )}

      <div className="bg-white border border-slate-200 rounded-lg px-5 py-3.5 flex flex-wrap items-center justify-between gap-4">
        <div className="space-y-1">
          <div className="text-xs text-slate-700">
            <span className="font-semibold text-slate-900">Import Reconciliation Mode: </span>
            Automatically registers faculty, divisions, batches, rooms, and expands aggregated lab loads.
          </div>
          <label className="inline-flex items-center gap-2 text-xs text-slate-700 cursor-pointer">
            <input
              type="checkbox"
              checked={autoGenerate}
              onChange={(e) => setAutoGenerate(e.target.checked)}
              className="rounded border-slate-300 text-blue-700 focus:ring-blue-600"
            />
            <span className="font-medium text-slate-800">
              Auto-generate timetable immediately after extracting any new load
            </span>
          </label>
        </div>
        <div className="inline-flex items-center p-1 bg-slate-100 rounded-md">
          <button
            type="button"
            onClick={() => setImportMode("replace")}
            className={`px-3 py-1.5 text-xs font-medium rounded transition-colors whitespace-nowrap ${
              importMode === "replace"
                ? "bg-white text-slate-900 shadow-xs"
                : "text-slate-600 hover:text-slate-900"
            }`}
          >
            Replace Active Dataset
          </button>
          <button
            type="button"
            onClick={() => setImportMode("merge")}
            className={`px-3 py-1.5 text-xs font-medium rounded transition-colors whitespace-nowrap ${
              importMode === "merge"
                ? "bg-white text-slate-900 shadow-xs"
                : "text-slate-600 hover:text-slate-900"
            }`}
          >
            Merge with Active
          </button>
        </div>
      </div>

      <section className="bg-white border border-slate-200 rounded-lg p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <h2 className="text-sm font-semibold text-slate-900 flex items-center gap-2">
              <FileText className="w-4 h-4 text-blue-700" />
              Structured PDF & Image Workload Extraction
            </h2>
            <p className="mt-1 text-xs text-slate-600">
              Extracts faculty TH/PR teaching load tables from any department PDF or image, reconciles divisions & labs, and generates the timetable.
            </p>
          </div>
          <label className="px-4 py-2 text-xs font-medium text-white bg-slate-900 hover:bg-slate-800 rounded-md cursor-pointer whitespace-nowrap shrink-0">
            {isBusy ? "Extracting & Generating..." : "Upload PDF / Image"}
            <input
              type="file"
              accept=".pdf,image/png,image/jpeg,image/webp"
              onChange={handleDocumentUpload}
              disabled={isBusy}
              className="sr-only"
            />
          </label>
        </div>

        {reconciledPreview && previewLoads.length > 0 && (
          <div className="space-y-3 pt-3 border-t border-slate-200">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="text-xs text-slate-700 font-mono tabular-nums">
                {reconciledPreview.classes.length} divisions · {reconciledPreview.batches.length} batches · {reconciledPreview.teachers.length} faculty · {previewLoads.length} load rows
              </div>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() =>
                    onApplyProblem(
                      reconciledPreview,
                      `Applied ${previewLoads.length} reconciled teaching loads.`,
                      false,
                      "Load Preview"
                    )
                  }
                  className="px-3 py-1.5 text-xs font-medium text-slate-700 bg-white border border-slate-200 rounded-md hover:bg-slate-50 transition-colors whitespace-nowrap"
                >
                  Load Into Workspace
                </button>
                <button
                  type="button"
                  onClick={() =>
                    onApplyProblem(
                      reconciledPreview,
                      `Loaded ${previewLoads.length} reconciled teaching loads and running CSP solver.`,
                      true,
                      "Extracted Load"
                    )
                  }
                  className="px-3.5 py-1.5 text-xs font-medium text-white bg-blue-700 rounded-md hover:bg-blue-800 transition-colors whitespace-nowrap"
                >
                  Apply & Generate Timetable
                </button>
              </div>
            </div>

            <div className="overflow-x-auto max-h-80 overflow-y-auto border border-slate-200 rounded-md">
              <table className="w-full text-xs text-left border-collapse">
                <thead className="bg-slate-50 border-b border-slate-200 text-slate-600 sticky top-0">
                  <tr>
                    <th className="px-3 py-2 font-medium">Division</th>
                    <th className="px-3 py-2 font-medium">Subject</th>
                    <th className="px-3 py-2 font-medium">Type</th>
                    <th className="px-3 py-2 font-medium text-right">Hrs/Wk</th>
                    <th className="px-3 py-2 font-medium">Faculty</th>
                    <th className="px-3 py-2 font-medium">Batch</th>
                  </tr>
                </thead>
                <tbody>
                  {previewLoads.map((row) => (
                    <tr key={row.id} className="border-b last:border-b-0 border-slate-100">
                      <td className="px-3 py-2 font-mono">{row.class_id}</td>
                      <td className="px-3 py-2">
                        <span className="font-mono font-medium">{row.subject_code}</span>{" "}
                        <span className="text-slate-600">{row.subject_name}</span>
                      </td>
                      <td className="px-3 py-2">{row.session_type}</td>
                      <td className="px-3 py-2 text-right font-mono tabular-nums">
                        {row.weekly_hours}
                      </td>
                      <td className="px-3 py-2 font-mono">{row.teacher_id}</td>
                      <td className="px-3 py-2 font-mono text-slate-600">
                        {row.batch_id ?? "—"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </section>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <section className="bg-white border border-slate-200 rounded-lg p-5 space-y-4">
          <div className="flex items-start justify-between gap-3">
            <div>
              <h2 className="text-sm font-semibold text-slate-900 flex items-center gap-2">
                <Database className="w-4 h-4 text-blue-700" />
                MariaDB / MySQL Dump Parser
              </h2>
              <p className="mt-1 text-xs text-slate-600">
                Deterministically parses <code className="font-mono">INSERT INTO</code> statements for classes, batches, rooms, faculty, and loads.
              </p>
            </div>
            <label className="px-3 py-1.5 text-xs font-medium text-slate-700 bg-slate-100 hover:bg-slate-200 rounded-md cursor-pointer whitespace-nowrap shrink-0">
              Upload .sql
              <input
                type="file"
                accept=".sql,text/sql,text/plain"
                onChange={handleSqlFileUpload}
                className="sr-only"
              />
            </label>
          </div>

          <textarea
            value={sqlText}
            onChange={(e) => setSqlText(e.target.value)}
            rows={8}
            spellCheck={false}
            className="w-full p-3 text-xs font-mono bg-slate-50 border border-slate-200 rounded-md text-slate-800 focus:outline-none focus:ring-2 focus:ring-blue-600"
          />

          <div className="flex items-center justify-between gap-3">
            <span className="text-xs text-slate-500 font-mono tabular-nums">
              Active problem: {problem.teaching_loads.length} loads
            </span>
            <button
              type="button"
              onClick={() => handleParseSql()}
              disabled={isBusy}
              className="px-4 py-2 text-xs font-medium text-white bg-blue-700 rounded-md hover:bg-blue-800 disabled:opacity-50 transition-colors whitespace-nowrap"
            >
              {isBusy ? "Parsing..." : "Parse & Solve SQL"}
            </button>
          </div>
        </section>

        <section className="bg-white border border-slate-200 rounded-lg p-5 space-y-4">
          <div className="flex items-start justify-between gap-3">
            <div>
              <h2 className="text-sm font-semibold text-slate-900 flex items-center gap-2">
                <FileSpreadsheet className="w-4 h-4 text-blue-700" />
                CSV, TSV & JSON Teaching Load Parser
              </h2>
              <p className="mt-1 text-xs text-slate-600">
                Parses structured workload spreadsheets and auto-reconciles faculty, divisions, and batch practicals.
              </p>
            </div>
            <label className="px-3 py-1.5 text-xs font-medium text-slate-700 bg-slate-100 hover:bg-slate-200 rounded-md cursor-pointer whitespace-nowrap shrink-0">
              Upload File
              <input
                type="file"
                accept=".csv,.tsv,.json"
                onChange={handleSpreadsheetUpload}
                className="sr-only"
              />
            </label>
          </div>

          <div className="flex items-center gap-1 p-1 bg-slate-100 rounded-md w-fit">
            {(["csv", "tsv", "json"] as const).map((fmt) => (
              <button
                key={fmt}
                type="button"
                onClick={() => setCsvFormat(fmt)}
                className={`px-2.5 py-1 text-xs font-medium rounded uppercase transition-colors ${
                  csvFormat === fmt
                    ? "bg-white text-slate-900 shadow-xs"
                    : "text-slate-600 hover:text-slate-900"
                }`}
              >
                {fmt}
              </button>
            ))}
          </div>

          <textarea
            value={csvText}
            onChange={(e) => setCsvText(e.target.value)}
            rows={6}
            spellCheck={false}
            className="w-full p-3 text-xs font-mono bg-slate-50 border border-slate-200 rounded-md text-slate-800 focus:outline-none focus:ring-2 focus:ring-blue-600"
          />

          <div className="flex items-center justify-end gap-2">
            <button
              type="button"
              onClick={() => handleParseSpreadsheet()}
              disabled={isBusy}
              className="px-4 py-2 text-xs font-medium text-white bg-blue-700 rounded-md hover:bg-blue-800 disabled:opacity-50 transition-colors whitespace-nowrap"
            >
              Validate & Preview
            </button>
          </div>
        </section>
      </div>
    </div>
  );
}
