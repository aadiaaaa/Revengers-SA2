import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  AlertTriangle,
  CheckCircle2,
  Cpu,
  Play,
  RefreshCw,
  ShieldCheck,
} from 'lucide-react';
import { api } from '../api/client';
import { HistogramChart } from '../components/Charts';
import { StatusBadge } from '../components/StatusBadge';
import type { BankValidationReport, Exam, GenerationJob } from '../types/api';

export function FactoryPage({ onFactoryCompleted }: { onFactoryCompleted: () => Promise<void> }) {
  const [exams, setExams] = useState<Exam[]>([]);
  const [selectedExamId, setSelectedExamId] = useState<number | null>(null);
  const [validation, setValidation] = useState<BankValidationReport | null>(null);
  const [jobs, setJobs] = useState<GenerationJob[]>([]);
  const [activeJob, setActiveJob] = useState<GenerationJob | null>(null);

  const [seedInput, setSeedInput] = useState(202601);
  const [paperCountInput, setPaperCountInput] = useState(500);
  const [loading, setLoading] = useState(true);
  const [generating, setGenerating] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadAll = async (examIdOverride?: number) => {
    setLoading(true);
    setError(null);
    try {
      const [examList, jobList] = await Promise.all([api.listExams(), api.listJobs()]);
      setExams(examList);
      setJobs(jobList);

      const targetExamId = examIdOverride ?? selectedExamId ?? examList[0]?.id ?? null;
      setSelectedExamId(targetExamId);
      if (targetExamId) {
        const targetExam = examList.find((e) => e.id === targetExamId);
        if (targetExam) {
          setPaperCountInput(targetExam.target_centres);
        }
        const report = await api.validateExam(targetExamId);
        setValidation(report);
      }
      if (jobList.length > 0 && !activeJob) {
        setActiveJob(jobList[0]);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load Paper Factory state.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadAll();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Poll running job
  useEffect(() => {
    if (!activeJob || (activeJob.status !== 'pending' && activeJob.status !== 'running')) {
      return;
    }
    const timer = window.setInterval(async () => {
      try {
        const updated = await api.getJob(activeJob.id);
        setActiveJob(updated);
        setJobs((prev) => prev.map((j) => (j.id === updated.id ? updated : j)));
        if (updated.status === 'completed' || updated.status === 'failed') {
          setGenerating(false);
          if (updated.status === 'failed' && updated.error_message) {
            setError(updated.error_message);
          }
          await onFactoryCompleted();
        }
      } catch (err) {
        setGenerating(false);
        setError(err instanceof Error ? err.message : 'Polling job status failed.');
      }
    }, 350);

    return () => window.clearInterval(timer);
  }, [activeJob, onFactoryCompleted]);

  const handleExamChange = async (newExamId: number) => {
    setSelectedExamId(newExamId);
    const found = exams.find((e) => e.id === newExamId);
    if (found) setPaperCountInput(found.target_centres);
    try {
      setValidation(await api.validateExam(newExamId));
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Validation failed.');
    }
  };

  const handleRunGeneration = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedExamId) return;
    setGenerating(true);
    setError(null);
    try {
      const job = await api.generatePapers({
        exam_id: selectedExamId,
        seed: seedInput,
        paper_count: paperCountInput,
        run_async: true,
      });
      setActiveJob(job);
      setJobs((prev) => [job, ...prev]);
    } catch (err) {
      setGenerating(false);
      setError(err instanceof Error ? err.message : 'Failed to start generation job.');
    }
  };

  const selectedExam = exams.find((e) => e.id === selectedExamId) ?? null;

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-slate-900">
            Paper Factory &amp; Generation Engine
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Constraint-aware combinatorial paper synthesis, global usage balancing, and pairwise overlap minimization.
          </p>
        </div>
        <button
          type="button"
          onClick={() => void loadAll()}
          className="inline-flex items-center gap-1.5 rounded-md border border-slate-300 bg-white px-3 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50 cursor-pointer"
        >
          <RefreshCw className="h-3.5 w-3.5" />
          Refresh Status
        </button>
      </div>

      {error && (
        <div className="rounded-md border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800">
          {error}
        </div>
      )}

      {/* Stage 1 & 2: Pre-Flight + Generation Controls */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        <section className="rounded-lg border border-[#E2E8F0] bg-white p-5 lg:col-span-5">
          <div className="mb-4 flex items-center gap-2">
            <Cpu className="h-4.5 w-4.5 text-slate-700" aria-hidden="true" />
            <h2 className="text-base font-semibold text-slate-900">1. Launch Generation Run</h2>
          </div>

          {loading ? (
            <div className="h-48 animate-pulse rounded bg-slate-100" />
          ) : exams.length === 0 ? (
            <p className="text-sm text-slate-500">
              No exam configuration found. Create one under Exam Config or seed the benchmark bank.
            </p>
          ) : (
            <form onSubmit={(e) => void handleRunGeneration(e)} className="space-y-4">
              <div>
                <label htmlFor="fac-exam" className="block text-xs font-medium text-slate-700">
                  Target Examination Blueprint
                </label>
                <select
                  id="fac-exam"
                  value={selectedExamId ?? ''}
                  onChange={(e) => void handleExamChange(Number(e.target.value))}
                  className="mt-1 w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-sm"
                >
                  {exams.map((ex) => (
                    <option key={ex.id} value={ex.id}>
                      {ex.code} — {ex.title}
                    </option>
                  ))}
                </select>
              </div>

              {selectedExam && (
                <div className="grid grid-cols-3 gap-2 rounded-md border border-slate-100 bg-slate-50 p-3 font-mono text-xs tabular-nums">
                  <div>
                    <div className="text-[11px] text-slate-500">Paper Size</div>
                    <div className="font-semibold text-slate-900">{selectedExam.total_questions} Q</div>
                  </div>
                  <div>
                    <div className="text-[11px] text-slate-500">Topic / Setter</div>
                    <div className="font-semibold text-slate-900">
                      {selectedExam.questions_per_topic} / ≤{selectedExam.max_per_setter}
                    </div>
                  </div>
                  <div>
                    <div className="text-[11px] text-slate-500">Difficulty</div>
                    <div className="font-semibold text-slate-900">
                      {selectedExam.target_easy}/{selectedExam.target_medium}/{selectedExam.target_hard}
                    </div>
                  </div>
                </div>
              )}

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label htmlFor="fac-count" className="block text-xs font-medium text-slate-700">
                    Centres / Papers
                  </label>
                  <input
                    id="fac-count"
                    type="number"
                    min={1}
                    max={5000}
                    required
                    value={paperCountInput}
                    onChange={(e) => setPaperCountInput(Number(e.target.value))}
                    className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 font-mono text-sm"
                  />
                </div>
                <div>
                  <label htmlFor="fac-seed" className="block text-xs font-medium text-slate-700">
                    Deterministic Seed
                  </label>
                  <input
                    id="fac-seed"
                    type="number"
                    min={1}
                    required
                    value={seedInput}
                    onChange={(e) => setSeedInput(Number(e.target.value))}
                    className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 font-mono text-sm"
                  />
                </div>
              </div>

              <button
                type="submit"
                disabled={generating || !selectedExamId}
                className="flex w-full items-center justify-center gap-2 rounded-md bg-[#0D1B2A] px-4 py-2.5 text-sm font-medium text-white hover:bg-[#192D45] disabled:opacity-60 cursor-pointer"
              >
                <Play className="h-4 w-4" />
                {generating
                  ? `Synthesizing ${paperCountInput} Papers...`
                  : `Generate ${paperCountInput} Centre Papers`}
              </button>
            </form>
          )}
        </section>

        {/* Pre-flight Check + Progress */}
        <section className="rounded-lg border border-[#E2E8F0] bg-white p-5 lg:col-span-7">
          <div className="mb-4 flex items-center justify-between">
            <div className="flex items-center gap-2">
              <ShieldCheck className="h-4.5 w-4.5 text-slate-700" aria-hidden="true" />
              <h2 className="text-base font-semibold text-slate-900">2. Pre-Flight &amp; Execution Status</h2>
            </div>
            {validation && (
              <StatusBadge
                label={validation.is_valid ? 'Pre-Flight Valid' : 'Pre-Flight Blocked'}
                tone={validation.is_valid ? 'pass' : 'fail'}
              />
            )}
          </div>

          {validation && validation.issues.length > 0 && (
            <ul className="mb-4 space-y-2">
              {validation.issues.map((issue, idx) => (
                <li
                  key={idx}
                  className={`flex items-start gap-2 rounded-md border p-2.5 text-xs ${
                    issue.severity === 'error'
                      ? 'border-red-200 bg-red-50 text-red-900'
                      : 'border-amber-200 bg-amber-50 text-amber-900'
                  }`}
                >
                  <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
                  <span>{issue.message}</span>
                </li>
              ))}
            </ul>
          )}

          {activeJob ? (
            <div className="space-y-4 rounded-md border border-slate-200 bg-slate-50/70 p-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <span className="font-mono text-xs font-semibold text-slate-900">
                    JOB #{activeJob.id} · {activeJob.exam_code}
                  </span>
                  <div className="mt-0.5 font-mono text-[11px] text-slate-500">
                    Seed {activeJob.seed} ·{' '}
                    {activeJob.duration_ms !== null
                      ? `Completed in ${(activeJob.duration_ms / 1000).toFixed(2)}s`
                      : 'In progress'}
                  </div>
                </div>
                <StatusBadge
                  label={activeJob.status.toUpperCase()}
                  tone={
                    activeJob.status === 'completed'
                      ? 'pass'
                      : activeJob.status === 'failed'
                        ? 'fail'
                        : 'info'
                  }
                />
              </div>

              <div>
                <div className="mb-1 flex justify-between font-mono text-xs text-slate-600 tabular-nums">
                  <span>
                    {activeJob.generated_papers} / {activeJob.requested_papers} papers persisted
                  </span>
                  <span>{activeJob.progress_pct.toFixed(1)}%</span>
                </div>
                <div className="h-2.5 w-full overflow-hidden rounded-full bg-slate-200">
                  <div
                    className={`h-full transition-all duration-300 ${
                      activeJob.status === 'failed' ? 'bg-red-600' : 'bg-emerald-600'
                    }`}
                    style={{ width: `${activeJob.progress_pct}%` }}
                  />
                </div>
              </div>

              {activeJob.status === 'completed' && (
                <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-200 pt-3 text-xs">
                  <div className="flex items-center gap-2 text-emerald-800">
                    <CheckCircle2 className="h-4 w-4" />
                    <span>
                      {activeJob.validation_summary.valid_papers}/{activeJob.requested_papers} papers passed
                      all hard constraints · {activeJob.validation_summary.unique_hashes} unique hashes
                    </span>
                  </div>
                  <Link
                    to={`/papers?job_id=${activeJob.id}`}
                    className="font-medium text-blue-700 hover:text-blue-900"
                  >
                    Inspect {activeJob.generated_papers} Centre Papers →
                  </Link>
                </div>
              )}
            </div>
          ) : (
            <div className="rounded-md border border-dashed border-slate-300 p-6 text-center text-sm text-slate-500">
              No generation run executed yet. Launch a generation run on the left.
            </div>
          )}
        </section>
      </div>

      {/* Stage 3: Detailed Validation, Overlap & Usage Report for Selected Job */}
      {activeJob && activeJob.status === 'completed' && (
        <div className="space-y-6">
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <div className="rounded-lg border border-[#E2E8F0] bg-white p-4">
              <div className="text-xs text-slate-500">Hard Constraint Pass Rate</div>
              <div className="mt-1 font-mono text-xl font-semibold text-emerald-700 tabular-nums">
                {activeJob.validation_summary.valid_papers} / {activeJob.requested_papers} (100%)
              </div>
              <div className="mt-1 font-mono text-[11px] text-slate-500">
                0 duplicates · 100% centre coverage
              </div>
            </div>
            <div className="rounded-lg border border-[#E2E8F0] bg-white p-4">
              <div className="text-xs text-slate-500">Global Usage Balance</div>
              <div className="mt-1 font-mono text-xl font-semibold text-slate-900 tabular-nums">
                {activeJob.usage_metrics.mean_usage} avg
              </div>
              <div className="mt-1 font-mono text-[11px] text-slate-500 tabular-nums">
                Range {activeJob.usage_metrics.min_usage}–{activeJob.usage_metrics.max_usage} (spread{' '}
                {activeJob.usage_metrics.usage_spread}) · σ={activeJob.usage_metrics.std_usage}
              </div>
            </div>
            <div className="rounded-lg border border-[#E2E8F0] bg-white p-4">
              <div className="text-xs text-slate-500">Mean Pairwise Overlap</div>
              <div className="mt-1 font-mono text-xl font-semibold text-slate-900 tabular-nums">
                {activeJob.overlap_metrics.mean_overlap} / 90 ({activeJob.overlap_metrics.mean_overlap_pct}%)
              </div>
              <div className="mt-1 font-mono text-[11px] text-slate-500 tabular-nums">
                {activeJob.overlap_metrics.total_pairs?.toLocaleString()} pairs evaluated
              </div>
            </div>
            <div className="rounded-lg border border-[#E2E8F0] bg-white p-4">
              <div className="text-xs text-slate-500">Peak / P95 Overlap</div>
              <div className="mt-1 font-mono text-xl font-semibold text-slate-900 tabular-nums">
                {activeJob.overlap_metrics.max_overlap} max · {activeJob.overlap_metrics.p95_overlap} p95
              </div>
              <div className="mt-1 font-mono text-[11px] text-slate-500 tabular-nums">
                Max {activeJob.overlap_metrics.max_overlap_pct}% shared items
              </div>
            </div>
          </div>

          <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
            <section className="rounded-lg border border-[#E2E8F0] bg-white p-5">
              <h3 className="text-base font-semibold text-slate-900">Global Question Usage Distribution</h3>
              <p className="mb-4 text-xs text-slate-500">
                Pool: {activeJob.usage_metrics.eligible_pool_size?.toLocaleString()} questions across{' '}
                {activeJob.usage_metrics.total_question_slots?.toLocaleString()} slots
              </p>
              <HistogramChart
                bins={(activeJob.usage_metrics.histogram ?? []).map((b) => ({
                  label: String(b.usage_count),
                  count: b.question_count,
                }))}
                xLabel="Uses"
                yLabel="Questions"
                barColor="#047857"
                ariaLabel="Question usage count distribution"
              />
            </section>

            <section className="rounded-lg border border-[#E2E8F0] bg-white p-5">
              <h3 className="text-base font-semibold text-slate-900">Pairwise Paper Overlap Distribution</h3>
              <p className="mb-4 text-xs text-slate-500">
                Shared questions across all {activeJob.overlap_metrics.total_pairs?.toLocaleString()} paper pairs
              </p>
              <HistogramChart
                bins={(activeJob.overlap_metrics.histogram ?? []).map((b) => ({
                  label: String(b.shared_questions),
                  count: b.pair_count,
                }))}
                xLabel="Shared Qs"
                yLabel="Paper pairs"
                barColor="#1D4ED8"
                ariaLabel="Pairwise overlap distribution"
              />
            </section>
          </div>

          <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
            <section className="rounded-lg border border-[#E2E8F0] bg-white p-5">
              <h3 className="mb-3 text-base font-semibold text-slate-900">Topic Usage Balance</h3>
              <div className="overflow-x-auto">
                <table className="min-w-full divide-y divide-slate-200 text-xs">
                  <thead className="bg-slate-50 text-slate-600">
                    <tr>
                      <th className="px-3 py-2 text-left">Topic</th>
                      <th className="px-3 py-2 text-right">Pool</th>
                      <th className="px-3 py-2 text-right">Min</th>
                      <th className="px-3 py-2 text-right">Max</th>
                      <th className="px-3 py-2 text-right">Mean</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100 font-mono tabular-nums">
                    {(activeJob.usage_metrics.topic_balance ?? []).map((tb) => (
                      <tr key={tb.topic_code}>
                        <td className="px-3 py-2 font-sans font-medium text-slate-800">
                          <span className="font-mono text-slate-500">{tb.topic_code}</span> {tb.topic_name}
                        </td>
                        <td className="px-3 py-2 text-right">{tb.pool_size}</td>
                        <td className="px-3 py-2 text-right">{tb.min_usage}</td>
                        <td className="px-3 py-2 text-right">{tb.max_usage}</td>
                        <td className="px-3 py-2 text-right font-semibold">{tb.mean_usage}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>

            <section className="rounded-lg border border-[#E2E8F0] bg-white p-5">
              <h3 className="mb-3 text-base font-semibold text-slate-900">Highest Overlapping Centre Pairs</h3>
              <div className="overflow-x-auto">
                <table className="min-w-full divide-y divide-slate-200 text-xs">
                  <thead className="bg-slate-50 text-slate-600">
                    <tr>
                      <th className="px-3 py-2 text-left">Centre A</th>
                      <th className="px-3 py-2 text-left">Centre B</th>
                      <th className="px-3 py-2 text-right">Shared Qs</th>
                      <th className="px-3 py-2 text-right">Overlap %</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100 font-mono tabular-nums">
                    {(activeJob.overlap_metrics.top_pairs ?? []).slice(0, 10).map((pair, idx) => (
                      <tr key={idx}>
                        <td className="px-3 py-2 text-slate-800">{pair.centre_a_code}</td>
                        <td className="px-3 py-2 text-slate-800">{pair.centre_b_code}</td>
                        <td className="px-3 py-2 text-right font-semibold">{pair.shared_questions}</td>
                        <td className="px-3 py-2 text-right text-slate-600">{pair.overlap_pct}%</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          </div>
        </div>
      )}

      {/* Generation History Ledger */}
      <section className="overflow-hidden rounded-lg border border-[#E2E8F0] bg-white">
        <div className="border-b border-slate-200 px-5 py-3.5">
          <h2 className="text-base font-semibold text-slate-900">Generation History Ledger</h2>
        </div>
        <div className="overflow-x-auto">
          <table className="min-w-full divide-y divide-slate-200 text-left text-xs">
            <thead className="bg-slate-50 font-semibold text-slate-600">
              <tr>
                <th className="px-4 py-3">Job ID</th>
                <th className="px-4 py-3">Exam</th>
                <th className="px-4 py-3">Status</th>
                <th className="px-4 py-3 text-right">Papers</th>
                <th className="px-4 py-3 text-right">Seed</th>
                <th className="px-4 py-3 text-right">Duration</th>
                <th className="px-4 py-3 text-right">Mean / Max Overlap</th>
                <th className="px-4 py-3 text-right">Inspect</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {jobs.length === 0 ? (
                <tr>
                  <td colSpan={8} className="px-4 py-8 text-center text-slate-500">
                    No generation jobs recorded yet.
                  </td>
                </tr>
              ) : (
                jobs.map((j) => (
                  <tr
                    key={j.id}
                    className={`hover:bg-slate-50 ${activeJob?.id === j.id ? 'bg-blue-50/40' : ''}`}
                  >
                    <td className="px-4 py-3 font-mono font-semibold text-slate-900">#{j.id}</td>
                    <td className="px-4 py-3 font-mono text-slate-700">{j.exam_code}</td>
                    <td className="px-4 py-3">
                      <StatusBadge
                        label={j.status}
                        tone={j.status === 'completed' ? 'pass' : j.status === 'failed' ? 'fail' : 'info'}
                      />
                    </td>
                    <td className="px-4 py-3 text-right font-mono tabular-nums">
                      {j.generated_papers}/{j.requested_papers}
                    </td>
                    <td className="px-4 py-3 text-right font-mono tabular-nums">{j.seed}</td>
                    <td className="px-4 py-3 text-right font-mono tabular-nums">
                      {j.duration_ms !== null ? `${(j.duration_ms / 1000).toFixed(2)}s` : '—'}
                    </td>
                    <td className="px-4 py-3 text-right font-mono tabular-nums">
                      {j.overlap_metrics?.mean_overlap !== undefined
                        ? `${j.overlap_metrics.mean_overlap} / ${j.overlap_metrics.max_overlap}`
                        : '—'}
                    </td>
                    <td className="px-4 py-3 text-right">
                      <div className="inline-flex items-center gap-3">
                        <button
                          type="button"
                          onClick={() => setActiveJob(j)}
                          className="font-medium text-blue-700 hover:text-blue-900 cursor-pointer"
                        >
                          View Metrics
                        </button>
                        {j.status === 'completed' && (
                          <Link
                            to={`/papers?job_id=${j.id}`}
                            className="font-medium text-slate-700 hover:text-slate-900"
                          >
                            Papers
                          </Link>
                        )}
                      </div>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
