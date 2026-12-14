import "dotenv/config";
import { spawn, type ChildProcess } from "node:child_process";
import crypto from "node:crypto";
import path from "node:path";
import express, { type Request, type Response } from "express";
import { GoogleGenAI, ThinkingLevel, Type } from "@google/genai";

const app = express();
const PORT = 3000;
const ROOT_DIR = process.cwd();

app.use(express.json({ limit: "25mb" }));

const activePythonJobs = new Map<string, ChildProcess>();

function runPythonBridge(
  command: string,
  payload: unknown = {},
  jobId?: string
): Promise<unknown> {
  return new Promise((resolve, reject) => {
    const child = spawn("python3", ["-m", "src.cli", command], {
      cwd: ROOT_DIR,
      stdio: ["pipe", "pipe", "pipe"],
    });

    if (jobId) {
      activePythonJobs.set(jobId, child);
    }

    let stdout = "";
    let stderr = "";
    child.stdout.on("data", (chunk: Buffer) => {
      stdout += chunk.toString("utf-8");
    });
    child.stderr.on("data", (chunk: Buffer) => {
      stderr += chunk.toString("utf-8");
    });

    child.on("error", (err) => {
      if (jobId) activePythonJobs.delete(jobId);
      reject(err);
    });

    child.on("close", (code, signal) => {
      if (jobId) activePythonJobs.delete(jobId);
      if (signal === "SIGTERM" || signal === "SIGKILL") {
        resolve({
          status: "CANCELLED",
          message: "Solver execution was cancelled.",
          sessions: [],
          metrics: {
            variables_count: 0,
            total_initial_candidates: 0,
            nodes_explored: 0,
            backtracks: 0,
            forward_prunings: 0,
            pigeonhole_prunings: 0,
            cache_hits: 0,
            cache_entries: 0,
            elapsed_ms: 0,
          },
        });
        return;
      }
      if (code !== 0) {
        reject(new Error(stderr.trim() || `Python exited with code ${code}`));
        return;
      }
      try {
        resolve(JSON.parse(stdout));
      } catch (parseErr) {
        reject(new Error(`Invalid JSON from Python bridge: ${(parseErr as Error).message}`));
      }
    });

    child.stdin.write(JSON.stringify(payload ?? {}));
    child.stdin.end();
  });
}

app.get("/api/health", (_req: Request, res: Response) => {
  res.json({ status: "ok", runtime: "express+python3.11" });
});

app.get("/api/sample-dataset", async (_req: Request, res: Response) => {
  try {
    const data = await runPythonBridge("sample");
    res.json(data);
  } catch (err) {
    res.status(500).json({ error: (err as Error).message });
  }
});

app.post("/api/ingest/sql", async (req: Request, res: Response) => {
  try {
    const sqlText = typeof req.body?.sql_text === "string" ? req.body.sql_text : "";
    if (!sqlText.trim()) {
      res.status(400).json({ error: "Provide non-empty sql_text." });
      return;
    }
    const data = await runPythonBridge("parse_sql", { sql: sqlText });
    res.json(data);
  } catch (err) {
    res.status(422).json({ error: (err as Error).message });
  }
});

app.post("/api/ingest/spreadsheet", async (req: Request, res: Response) => {
  try {
    const content = typeof req.body?.content === "string" ? req.body.content : "";
    const format = typeof req.body?.format === "string" ? req.body.format : "csv";
    const mode = req.body?.mode === "merge" ? "merge" : "replace";
    const baseProblem = req.body?.base_problem;
    if (!content.trim()) {
      res.status(400).json({ error: "Provide non-empty spreadsheet content." });
      return;
    }
    const data = await runPythonBridge("parse_spreadsheet", {
      content,
      format,
      mode,
      base_problem: baseProblem,
    });
    res.json(data);
  } catch (err) {
    res.status(422).json({ error: (err as Error).message });
  }
});

app.post("/api/ingest/reconcile", async (req: Request, res: Response) => {
  try {
    const data = await runPythonBridge("reconcile", req.body);
    res.json(data);
  } catch (err) {
    res.status(422).json({ error: (err as Error).message });
  }
});

interface ParsedGeminiError {
  statusCode: number;
  message: string;
  isTransient: boolean;
}

function parseGeminiApiError(err: unknown): ParsedGeminiError {
  const errObj = (err && typeof err === "object" ? err : {}) as {
    name?: string;
    status?: number;
    code?: number;
    message?: string;
  };
  let rawMessage =
    typeof errObj.message === "string"
      ? errObj.message
      : err instanceof Error
        ? err.message
        : String(err);

  let statusCode =
    typeof errObj.status === "number"
      ? errObj.status
      : typeof errObj.code === "number"
        ? errObj.code
        : 500;
  let apiStatus = "";

  const trimmed = rawMessage.trim();
  if (trimmed.startsWith("{")) {
    try {
      const parsed = JSON.parse(trimmed) as {
        error?: { code?: number; status?: string; message?: string };
      };
      if (parsed?.error) {
        if (typeof parsed.error.code === "number") statusCode = parsed.error.code;
        if (typeof parsed.error.status === "string") apiStatus = parsed.error.status;
        if (typeof parsed.error.message === "string") rawMessage = parsed.error.message;
      }
    } catch {
      // Keep original rawMessage when not valid JSON
    }
  }

  const combined = `${errObj.name || ""} ${statusCode} ${apiStatus} ${rawMessage}`.toLowerCase();
  const isTimeout =
    errObj.name === "TimeoutError" ||
    errObj.name === "AbortError" ||
    combined.includes("timed out") ||
    combined.includes("timeout") ||
    combined.includes("aborted");
  const isTransient =
    isTimeout ||
    statusCode === 503 ||
    statusCode === 429 ||
    statusCode === 502 ||
    statusCode === 504 ||
    statusCode === 500 ||
    combined.includes("unavailable") ||
    combined.includes("high demand") ||
    combined.includes("overloaded") ||
    combined.includes("resource_exhausted") ||
    combined.includes("econnreset") ||
    combined.includes("etimedout") ||
    combined.includes("fetch failed");

  if (statusCode === 503 || isTimeout || combined.includes("unavailable") || combined.includes("high demand")) {
    return {
      statusCode: 503,
      isTransient: true,
      message:
        "Document extraction AI models are temporarily busy (503). Please wait a few seconds and click Retry, or import via CSV/SQL.",
    };
  }

  if (statusCode === 429 || combined.includes("resource_exhausted")) {
    return {
      statusCode: 429,
      isTransient: true,
      message:
        "AI document extraction rate limit reached (429). Please wait a few seconds and retry, or use CSV/SQL import.",
    };
  }

  if (statusCode === 400 || statusCode === 403 || combined.includes("api_key_invalid") || combined.includes("permission_denied")) {
    return {
      statusCode: statusCode === 403 ? 403 : 400,
      isTransient: false,
      message:
        "Gemini API key was rejected or lacks permission. Please verify GEMINI_API_KEY in Settings > Secrets.",
    };
  }

  return {
    statusCode: statusCode >= 400 && statusCode < 600 ? statusCode : 500,
    isTransient,
    message: rawMessage || "Document extraction failed.",
  };
}

function sleepMs(ms: number): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

async function generateExtractionWithFallback(
  ai: GoogleGenAI,
  contentsWithSchema: { parts: Array<Record<string, unknown>> },
  contentsJsonOnly: { parts: Array<Record<string, unknown>> },
  schemaConfig: Record<string, unknown>,
  jsonOnlyConfig: Record<string, unknown>
) {
  const candidates: Array<{
    model: string;
    maxAttempts: number;
    timeoutMs: number;
    useSchema: boolean;
    thinkingLevel?: ThinkingLevel;
  }> = [
    { model: "gemini-3.5-flash-lite", maxAttempts: 1, timeoutMs: 15000, useSchema: true },
    { model: "gemini-3.5-flash-lite", maxAttempts: 2, timeoutMs: 15000, useSchema: false },
    {
      model: "gemini-4-hydrogen",
      maxAttempts: 1,
      timeoutMs: 15000,
      useSchema: true,
      thinkingLevel: ThinkingLevel.LOW,
    },
  ];

  let lastError: unknown;
  for (const { model, maxAttempts, timeoutMs, useSchema, thinkingLevel } of candidates) {
    for (let attempt = 1; attempt <= maxAttempts; attempt++) {
      try {
        const config: Record<string, unknown> = {
          ...(useSchema ? schemaConfig : jsonOnlyConfig),
          abortSignal: AbortSignal.timeout(timeoutMs),
        };
        if (thinkingLevel) {
          config.thinkingConfig = { thinkingLevel };
        }
        const response = await ai.models.generateContent({
          model,
          contents: useSchema ? contentsWithSchema : contentsJsonOnly,
          config,
        });
        return { response, modelUsed: model };
      } catch (err) {
        lastError = err;
        const parsed = parseGeminiApiError(err);
        if (!parsed.isTransient) {
          throw err;
        }
        if (attempt < maxAttempts) {
          const baseDelay = 600 * Math.pow(2, attempt - 1);
          const jitter = Math.floor(Math.random() * 250);
          await sleepMs(baseDelay + jitter);
        }
      }
    }
  }
  throw lastError;
}

app.post("/api/ingest/document", async (req: Request, res: Response) => {
  try {
    const apiKey = process.env.GEMINI_API_KEY;
    if (!apiKey) {
      res.status(500).json({ error: "GEMINI_API_KEY is not configured in environment secrets." });
      return;
    }

    const base64Data = typeof req.body?.base64 === "string" ? req.body.base64 : "";
    const mimeType = typeof req.body?.mimeType === "string" ? req.body.mimeType : "application/pdf";
    const filename = typeof req.body?.filename === "string" ? req.body.filename : "teaching_load.pdf";
    const mode = req.body?.mode === "merge" ? "merge" : "replace";
    const baseProblem = req.body?.base_problem;

    if (!base64Data) {
      res.status(400).json({ error: "Provide base64-encoded PDF or image file." });
      return;
    }

    const ai = new GoogleGenAI({
      apiKey,
      httpOptions: {
        headers: {
          "User-Agent": "aistudio-build",
        },
      },
    });

    const basePrompt =
      `Extract every college teaching load row from '${filename}'. Follow these exact rules:\n` +
      `1. Skip summary/footer total rows (e.g. 'Total Load', 'Grand Total').\n` +
      `2. When Faculty Name or Sr. No. cells span multiple vertically merged rows, carry forward that faculty member's teacher_name and short teacher_id onto every subject row in that block.\n` +
      `3. If a subject row has BOTH Theory/Tutorial (TH/L/TUT) load AND Practical/Lab (PR/P/Lab) load, emit TWO separate rows: ` +
      `one with session_type='LECTURE' (weekly_hours = TH + TUT hours) and one with session_type='PRACTICAL' (weekly_hours = PR hours). Skip any component with 0 hours.\n` +
      `4. Preserve the document's actual department and division names cleanly (e.g., 'FY-DS', 'SY-DS-A', 'TE-CSE-A', 'SE-IT-B', 'BTech-AIDS'). If a subject covers multiple divisions (e.g., 'SY A & B', 'TE-CSE A & B'), split it into separate rows per division dividing weekly_hours evenly or keep the combined division label.\n` +
      `5. For PRACTICAL rows, omit batch_id unless specific batch IDs like B1/B2/B3 are explicitly printed on that row.\n` +
      `6. Leave required_room_tags as [] unless a specialized hardware/software lab requirement is explicitly printed.`;

    const filePart = {
      inlineData: {
        mimeType,
        data: base64Data,
      },
    };

    const jsonSchemaHint =
      `\n\nReturn strictly valid JSON object: ` +
      `{"source_summary": string, "rows": [{"class_id": string, "subject_code": string, "subject_name": string, "session_type": "LECTURE"|"PRACTICAL", "weekly_hours": integer, "teacher_id": string, "teacher_name": string, "batch_id": string|null, "required_room_tags": string[]}]}`;

    const systemInstruction =
      "You are a precise academic workload extraction parser. Extract only teaching load rows present in the document; never invent rows or schedule time slots.";

    const { response, modelUsed } = await generateExtractionWithFallback(
      ai,
      { parts: [filePart, { text: basePrompt }] },
      { parts: [filePart, { text: basePrompt + jsonSchemaHint }] },
      {
        systemInstruction,
        responseMimeType: "application/json",
        responseSchema: {
          type: Type.OBJECT,
          properties: {
            source_summary: {
              type: Type.STRING,
              description: "Brief summary of the extracted workload document.",
            },
            rows: {
              type: Type.ARRAY,
              items: {
                type: Type.OBJECT,
                properties: {
                  class_id: { type: Type.STRING },
                  subject_code: { type: Type.STRING },
                  subject_name: { type: Type.STRING },
                  session_type: { type: Type.STRING },
                  weekly_hours: { type: Type.INTEGER },
                  teacher_id: { type: Type.STRING },
                  teacher_name: { type: Type.STRING },
                  batch_id: { type: Type.STRING },
                  required_room_tags: {
                    type: Type.ARRAY,
                    items: { type: Type.STRING },
                  },
                },
                required: [
                  "class_id",
                  "subject_code",
                  "subject_name",
                  "session_type",
                  "weekly_hours",
                  "teacher_id",
                ],
              },
            },
          },
          required: ["source_summary", "rows"],
        },
      },
      {
        systemInstruction,
        responseMimeType: "application/json",
      }
    );

    const rawJsonText = (response.text ?? "{}")
      .trim()
      .replace(/^```(?:json)?\s*/i, "")
      .replace(/\s*```$/i, "")
      .trim();
    const parsed = JSON.parse(rawJsonText || "{}") as {
      source_summary?: string;
      rows?: Array<Record<string, unknown>>;
    };
    const rawRows = Array.isArray(parsed.rows) ? parsed.rows : [];
    const reconciled = (await runPythonBridge("reconcile", {
      base_problem: baseProblem,
      rows: rawRows,
      mode,
      source_hint: `${filename} ${parsed.source_summary || ""}`,
    })) as { problem: { teaching_loads: unknown[] } };

    res.json({
      source_summary: parsed.source_summary || `Extracted ${rawRows.length} rows from ${filename}`,
      model_used: modelUsed,
      raw_rows: rawRows,
      teaching_loads: reconciled.problem.teaching_loads,
      problem: reconciled.problem,
      count: reconciled.problem.teaching_loads.length,
    });
  } catch (err) {
    const parsedErr = parseGeminiApiError(err);
    res.status(parsedErr.statusCode).json({
      error: parsedErr.message,
      retryable: parsedErr.isTransient,
    });
  }
});

app.post("/api/timetable/feasibility", async (req: Request, res: Response) => {
  try {
    const data = await runPythonBridge("feasibility", req.body);
    res.json(data);
  } catch (err) {
    res.status(422).json({ error: (err as Error).message });
  }
});

app.post("/api/timetable/solve", async (req: Request, res: Response) => {
  const jobId = typeof req.body?.job_id === "string" ? req.body.job_id : crypto.randomUUID();
  try {
    const result = await runPythonBridge("solve", req.body, jobId);
    res.json({ job_id: jobId, result });
  } catch (err) {
    res.status(500).json({ error: (err as Error).message });
  }
});

app.post("/api/timetable/cancel/:jobId", (req: Request, res: Response) => {
  const jobId = String(req.params.jobId || "");
  const child = activePythonJobs.get(jobId);
  if (!child) {
    res.json({ job_id: jobId, cancelled: false });
    return;
  }
  child.kill("SIGTERM");
  res.json({ job_id: jobId, cancelled: true });
});

app.post("/api/timetable/verify", async (req: Request, res: Response) => {
  try {
    const data = await runPythonBridge("verify", req.body);
    res.json(data);
  } catch (err) {
    res.status(422).json({ error: (err as Error).message });
  }
});

async function startServer() {
  if (process.env.NODE_ENV !== "production") {
    const { createServer: createViteServer } = await import("vite");
    const vite = await createViteServer({
      server: { middlewareMode: true },
      appType: "spa",
    });
    app.use(vite.middlewares);
  } else {
    app.use(express.static(path.resolve(ROOT_DIR, "dist")));
    app.get("/{*splat}", (_req: Request, res: Response) => {
      res.sendFile(path.resolve(ROOT_DIR, "dist", "index.html"));
    });
  }

  app.listen(PORT, "0.0.0.0", () => {
    console.log(`NexusGrid Timetable Engine running on http://0.0.0.0:${PORT}`);
  });
}

startServer();
