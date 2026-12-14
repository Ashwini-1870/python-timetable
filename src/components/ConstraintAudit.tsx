import { CheckCircle2, XCircle, AlertTriangle } from "lucide-react";
import type {
  FeasibilityReport,
  HardConstraintDefinition,
  SolverMetrics,
  VerificationReport,
} from "../types/timetable";

interface ConstraintAuditProps {
  constraints: HardConstraintDefinition[];
  feasibility: FeasibilityReport | null;
  verification: VerificationReport | null;
  metrics: SolverMetrics | null;
  onRunFeasibility: () => void;
}

export function ConstraintAudit({
  constraints,
  feasibility,
  verification,
  metrics,
  onRunFeasibility,
}: ConstraintAuditProps) {
  const resultMap = new Map(
    (verification?.results ?? []).map((r) => [r.code, r])
  );

  return (
    <div className="space-y-6">
      {metrics && (
        <div className="bg-white border border-slate-200 rounded-lg p-5">
          <h2 className="text-sm font-semibold text-slate-900">
            Solver Execution Metrics
          </h2>
          <div className="mt-4 grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-8 gap-4">
            {[
              { label: "CSP Variables", val: metrics.variables_count },
              { label: "Domain Tuples", val: metrics.total_initial_candidates },
              { label: "Nodes Explored", val: metrics.nodes_explored },
              { label: "Backtracks", val: metrics.backtracks },
              { label: "Forward Prunes", val: metrics.forward_prunings },
              { label: "Pigeonhole Cuts", val: metrics.pigeonhole_prunings },
              { label: "Cache Hits", val: metrics.cache_hits },
              { label: "Elapsed (ms)", val: metrics.elapsed_ms },
            ].map((item) => (
              <div key={item.label} className="border border-slate-200 rounded-md p-3">
                <div className="text-xs text-slate-500">{item.label}</div>
                <div className="mt-1 text-lg font-semibold font-mono tabular-nums text-slate-900">
                  {item.val}
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      <div className="bg-white border border-slate-200 rounded-lg p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-sm font-semibold text-slate-900">
              Pre-Generation Feasibility Diagnostics
            </h2>
            <p className="mt-0.5 text-xs text-slate-600">
              Supply vs. demand audit across classrooms, laboratories, teacher hours, and fixed slots.
            </p>
          </div>
          <button
            type="button"
            onClick={onRunFeasibility}
            className="px-3 py-1.5 text-xs font-medium text-slate-700 bg-slate-100 hover:bg-slate-200 rounded-md transition-colors whitespace-nowrap"
          >
            Re-run Feasibility Check
          </button>
        </div>

        {feasibility ? (
          <div className="space-y-3">
            <div
              className={`px-3.5 py-2.5 rounded-md border text-xs flex items-center gap-2 ${
                feasibility.is_feasible
                  ? "bg-emerald-50 border-emerald-200 text-emerald-900"
                  : "bg-rose-50 border-rose-200 text-rose-900"
              }`}
            >
              {feasibility.is_feasible ? (
                <CheckCircle2 className="w-4 h-4 text-emerald-700 shrink-0" />
              ) : (
                <AlertTriangle className="w-4 h-4 text-rose-700 shrink-0" />
              )}
              <span>
                {feasibility.is_feasible
                  ? "Pre-solve resource supply satisfies demand across all divisions, faculty, and labs."
                  : `Detected ${feasibility.issues.length} blocking feasibility issue(s).`}
              </span>
            </div>

            {Object.keys(feasibility.summary).length > 0 && (
              <div className="grid grid-cols-2 sm:grid-cols-5 gap-3 text-xs">
                <div className="p-2.5 bg-slate-50 border border-slate-200 rounded">
                  <div className="text-slate-500">Lecture Demand / Supply</div>
                  <div className="mt-1 font-mono tabular-nums font-medium text-slate-900">
                    {feasibility.summary.total_lecture_hours}h / {feasibility.summary.classroom_supply_hours}h
                  </div>
                </div>
                <div className="p-2.5 bg-slate-50 border border-slate-200 rounded">
                  <div className="text-slate-500">Lab Demand / Supply</div>
                  <div className="mt-1 font-mono tabular-nums font-medium text-slate-900">
                    {feasibility.summary.total_practical_hours}h / {feasibility.summary.lab_supply_hours}h
                  </div>
                </div>
                <div className="p-2.5 bg-slate-50 border border-slate-200 rounded">
                  <div className="text-slate-500">Divisions / Batches</div>
                  <div className="mt-1 font-mono tabular-nums font-medium text-slate-900">
                    {feasibility.summary.classes} / {feasibility.summary.batches}
                  </div>
                </div>
                <div className="p-2.5 bg-slate-50 border border-slate-200 rounded">
                  <div className="text-slate-500">Classrooms / Labs</div>
                  <div className="mt-1 font-mono tabular-nums font-medium text-slate-900">
                    {feasibility.summary.classrooms} / {feasibility.summary.laboratories}
                  </div>
                </div>
                <div className="p-2.5 bg-slate-50 border border-slate-200 rounded">
                  <div className="text-slate-500">Faculty Count</div>
                  <div className="mt-1 font-mono tabular-nums font-medium text-slate-900">
                    {feasibility.summary.teachers}
                  </div>
                </div>
              </div>
            )}

            {feasibility.issues.length > 0 && (
              <div className="border border-rose-200 rounded-md overflow-hidden">
                <table className="w-full text-xs text-left border-collapse">
                  <thead className="bg-rose-50 border-b border-rose-200 text-rose-900">
                    <tr>
                      <th className="px-3 py-2 font-medium">Constraint</th>
                      <th className="px-3 py-2 font-medium">Entity</th>
                      <th className="px-3 py-2 font-medium">Diagnostic</th>
                    </tr>
                  </thead>
                  <tbody>
                    {feasibility.issues.map((issue, idx) => (
                      <tr key={idx} className="border-b last:border-b-0 border-rose-100">
                        <td className="px-3 py-2 font-mono">{issue.constraint_code}</td>
                        <td className="px-3 py-2 font-mono">{issue.entity}</td>
                        <td className="px-3 py-2 text-rose-800">{issue.message}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        ) : (
          <p className="text-xs text-slate-500">
            Click Re-run Feasibility Check or Generate Timetable to inspect resource supply diagnostics.
          </p>
        )}
      </div>

      <div className="bg-white border border-slate-200 rounded-lg overflow-hidden">
        <div className="px-5 py-4 border-b border-slate-200 flex items-center justify-between gap-4">
          <div>
            <h2 className="text-sm font-semibold text-slate-900">
              Independent 20-Constraint Verification Ledger
            </h2>
            <p className="mt-0.5 text-xs text-slate-600">
              Post-solve verification across every hard constraint (HC01–HC20).
            </p>
          </div>
          {verification && (
            <span
              className={`text-xs font-medium font-mono tabular-nums ${
                verification.is_feasible ? "text-emerald-700" : "text-rose-700"
              }`}
            >
              {verification.passed_count} / {verification.total_constraints} Passed
            </span>
          )}
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-xs text-left border-collapse">
            <thead className="bg-slate-50 border-b border-slate-200 text-slate-600">
              <tr>
                <th className="px-4 py-2.5 font-medium w-20">Code</th>
                <th className="px-4 py-2.5 font-medium w-64">Hard Constraint</th>
                <th className="px-4 py-2.5 font-medium">Specification</th>
                <th className="px-4 py-2.5 font-medium w-32 text-right">Status</th>
              </tr>
            </thead>
            <tbody>
              {constraints.map((hc) => {
                const res = resultMap.get(hc.code);
                return (
                  <tr key={hc.code} className="border-b last:border-b-0 border-slate-100 hover:bg-slate-50/70">
                    <td className="px-4 py-2.5 font-mono font-semibold text-slate-800">
                      {hc.code}
                    </td>
                    <td className="px-4 py-2.5 font-medium text-slate-900">{hc.name}</td>
                    <td className="px-4 py-2.5 text-slate-600">
                      <div>{hc.description}</div>
                      {res && res.violations.length > 0 && (
                        <div className="mt-1 text-rose-700 font-mono">
                          {res.violations[0]}
                        </div>
                      )}
                    </td>
                    <td className="px-4 py-2.5 text-right whitespace-nowrap">
                      {!res ? (
                        <span className="text-slate-400">Pending</span>
                      ) : res.passed ? (
                        <span className="inline-flex items-center gap-1 text-emerald-700 font-medium">
                          <CheckCircle2 className="w-3.5 h-3.5" />
                          Verified
                        </span>
                      ) : (
                        <span className="inline-flex items-center gap-1 text-rose-700 font-medium">
                          <XCircle className="w-3.5 h-3.5" />
                          Failed ({res.violations.length})
                        </span>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
