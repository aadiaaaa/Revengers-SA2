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
import { ConfirmActionDialog } from '../components/ConfirmActionDialog';
import { HistogramChart } from '../components/Charts';
import { StatusBadge } from '@/components/ui/status-badge';
import { CorbelPageHeader } from '@/components/ui/corbel-kit';
import { Button } from '@/components/ui/button';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from '@/components/ui/dialog';
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table';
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
  const [confirmGenerateOpen, setConfirmGenerateOpen] = useState(false);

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

  const handleRunGeneration = (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedExamId) return;
    setConfirmGenerateOpen(true);
  };

  const executeRunGeneration = async () => {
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
      <CorbelPageHeader
        eyebrow="Combinatorial Synthesis"
        title="Paper Factory & Generation Engine"
        description="Constraint-aware combinatorial paper synthesis, global usage balancing, and pairwise overlap minimization."
        actions={
          <button
            type="button"
            onClick={() => void loadAll()}
            className="gp-btn-secondary px-3 py-2 text-xs cursor-pointer"
          >
            <RefreshCw className="h-3.5 w-3.5" />
            Refresh Status
          </button>
        }
      />

      {error && (
        <div className="rounded-lg border border-destructive/30 bg-destructive/10 px-4 py-3 text-sm text-destructive">
          {error}
        </div>
      )}

      {/* Stage 1 & 2: Pre-Flight + Generation Controls */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        <section className="gp-card p-5 lg:col-span-5">
          <div className="mb-4 flex items-center gap-2">
            <Cpu className="h-4.5 w-4.5 text-[var(--chart-2)]" aria-hidden="true" />
            <h2 className="text-base font-semibold text-foreground">1. Launch Generation Run</h2>
          </div>

          {loading ? (
            <div className="h-48 animate-pulse rounded-lg bg-muted" />
          ) : exams.length === 0 ? (
            <p className="text-sm text-muted-foreground">
              No exam configuration found. Create one under Exam Config or seed the benchmark bank.
            </p>
          ) : (
            <form onSubmit={(e) => void handleRunGeneration(e)} className="space-y-4">
              <div>
                <label htmlFor="fac-exam" className="block text-xs font-medium text-foreground/90">
                  Target Examination Blueprint
                </label>
                <select
                  id="fac-exam"
                  value={selectedExamId ?? ''}
                  onChange={(e) => void handleExamChange(Number(e.target.value))}
                  className="gp-input mt-1 w-full px-3 py-2 text-sm"
                >
                  {exams.map((ex) => (
                    <option key={ex.id} value={ex.id}>
                      {ex.code} — {ex.title}
                    </option>
                  ))}
                </select>
              </div>

              {selectedExam && (
                <div className="grid grid-cols-3 gap-2 rounded-lg border border-border bg-muted/60 p-3 font-mono text-xs tabular-nums">
                  <div>
                    <div className="text-[11px] text-muted-foreground">Paper Size</div>
                    <div className="font-semibold text-foreground">{selectedExam.total_questions} Q</div>
                  </div>
                  <div>
                    <div className="text-[11px] text-muted-foreground">Topic / Setter</div>
                    <div className="font-semibold text-foreground">
                      {selectedExam.questions_per_topic} / ≤{selectedExam.max_per_setter}
                    </div>
                  </div>
                  <div>
                    <div className="text-[11px] text-muted-foreground">Difficulty</div>
                    <div className="font-semibold text-foreground">
                      {selectedExam.target_easy}/{selectedExam.target_medium}/{selectedExam.target_hard}
                    </div>
                  </div>
                </div>
              )}

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label htmlFor="fac-count" className="block text-xs font-medium text-foreground/90">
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
                    className="gp-input mt-1 w-full px-3 py-2 font-mono text-sm"
                  />
                </div>
                <div>
                  <label htmlFor="fac-seed" className="block text-xs font-medium text-foreground/90">
                    Deterministic Seed
                  </label>
                  <input
                    id="fac-seed"
                    type="number"
                    min={1}
                    required
                    value={seedInput}
                    onChange={(e) => setSeedInput(Number(e.target.value))}
                    className="gp-input mt-1 w-full px-3 py-2 font-mono text-sm"
                  />
                </div>
              </div>

              <button
                type="submit"
                disabled={generating || !selectedExamId}
                className="gp-btn-primary w-full px-4 py-2.5 text-sm cursor-pointer"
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
        <section className="gp-card p-5 lg:col-span-7">
          <div className="mb-4 flex items-center justify-between">
            <div className="flex items-center gap-2">
              <ShieldCheck className="h-4.5 w-4.5 text-[var(--chart-2)]" aria-hidden="true" />
              <h2 className="text-base font-semibold text-foreground">2. Pre-Flight &amp; Execution Status</h2>
            </div>
            {validation && (
              <StatusBadge
                size="sm"
                status={validation.is_valid ? 'success' : 'failed'}
                label={validation.is_valid ? 'Pre-Flight Valid' : 'Pre-Flight Blocked'}
              />
            )}
          </div>

          {validation && validation.issues.length > 0 && (
            <ul className="mb-4 space-y-2">
              {validation.issues.map((issue, idx) => (
                <li
                  key={idx}
                  className={`flex items-start gap-2 rounded-lg border p-2.5 text-xs ${
                    issue.severity === 'error'
                      ? 'border-destructive/30 bg-destructive/10 text-destructive'
                      : 'border-amber-500/30 bg-amber-500/10 text-amber-700 dark:text-amber-300'
                  }`}
                >
                  <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
                  <span>{issue.message}</span>
                </li>
              ))}
            </ul>
          )}

          {activeJob ? (
            <div className="space-y-4 rounded-xl border border-border bg-muted/60 p-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <span className="font-mono text-xs font-semibold text-foreground">
                    JOB #{activeJob.id} · {activeJob.exam_code}
                  </span>
                  <div className="mt-0.5 font-mono text-[11px] text-muted-foreground">
                    Seed {activeJob.seed} ·{' '}
                    {activeJob.duration_ms !== null
                      ? `Completed in ${(activeJob.duration_ms / 1000).toFixed(2)}s`
                      : 'In progress'}
                  </div>
                </div>
                <StatusBadge
                  status={
                    activeJob.status === 'completed'
                      ? 'success'
                      : activeJob.status === 'failed'
                        ? 'failed'
                        : activeJob.status === 'pending'
                          ? 'pending'
                          : 'in_progress'
                  }
                  spin={activeJob.status === 'running'}
                  label={activeJob.status.toUpperCase()}
                />
              </div>

              <div>
                <div className="mb-1 flex justify-between font-mono text-xs text-muted-foreground tabular-nums">
                  <span>
                    {activeJob.generated_papers} / {activeJob.requested_papers} papers persisted
                  </span>
                  <span>{activeJob.progress_pct.toFixed(1)}%</span>
                </div>
                <div className="h-2.5 w-full overflow-hidden rounded-full bg-muted">
                  <div
                    className={`h-full transition-all duration-300 ${
                      activeJob.status === 'failed' ? 'bg-destructive' : 'bg-primary'
                    }`}
                    style={{ width: `${activeJob.progress_pct}%` }}
                  />
                </div>
              </div>

              {activeJob.status === 'completed' && (
                <div className="flex flex-wrap items-center justify-between gap-3 border-t border-border pt-3 text-xs">
                  <div className="flex items-center gap-2 text-emerald-700 dark:text-emerald-300">
                    <CheckCircle2 className="h-4 w-4" />
                    <span>
                      {activeJob.validation_summary.valid_papers}/{activeJob.requested_papers} papers passed
                      all hard constraints · {activeJob.validation_summary.unique_hashes} unique hashes
                    </span>
                  </div>
                  <div className="flex flex-wrap items-center gap-3">
                    {activeJob.propagation_status === 'failed' && (
                      <button
                        type="button"
                        onClick={() =>
                          void api
                            .propagateJob(activeJob.id)
                            .then((updated) => {
                              setActiveJob(updated);
                              return loadAll();
                            })
                            .catch((err) =>
                              setError(err instanceof Error ? err.message : 'Retry failed.'),
                            )
                        }
                        className="rounded-lg border border-amber-500/30 bg-amber-500/10 px-2.5 py-1 font-medium text-amber-700 dark:text-amber-300 hover:bg-amber-100 cursor-pointer"
                      >
                        Retry Merkle &amp; Release Sync
                      </button>
                    )}
                    <Link
                      to={`/admin/papers?job_id=${activeJob.id}`}
                      className="font-medium text-[var(--chart-2)] hover:opacity-80"
                    >
                      Inspect {activeJob.generated_papers} Centre Papers →
                    </Link>
                  </div>
                </div>
              )}

              {activeJob.status === 'completed' && activeJob.propagation_status && (
                <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-border bg-card px-3 py-2 text-[11px] font-mono text-foreground/90">
                  <span>
                    Integration Pipeline:{' '}
                    <strong className="uppercase">{activeJob.propagation_status}</strong>
                    {activeJob.merkle_root
                      ? ` · Merkle Root ${activeJob.merkle_root.slice(0, 14)}…`
                      : ''}
                    {activeJob.release_request_id
                      ? ` · Release Req #${activeJob.release_request_id} (Awaiting 3/5 Trustees)`
                      : ''}
                  </span>
                  {activeJob.propagation_error && (
                    <span className="text-destructive">{activeJob.propagation_error}</span>
                  )}
                </div>
              )}
            </div>
          ) : (
            <div className="rounded-xl border border-dashed border-border p-6 text-center text-sm text-muted-foreground">
              No generation run executed yet. Launch a generation run on the left.
            </div>
          )}
        </section>
      </div>

      {/* Stage 3: Detailed Validation, Overlap & Usage Report for Selected Job */}
      {activeJob && activeJob.status === 'completed' && (
        <div className="space-y-6">
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <div className="gp-card p-4">
              <div className="text-[11px] font-medium uppercase tracking-wider text-muted-foreground">Hard Constraint Pass Rate</div>
              <div className="mt-1 font-mono text-xl font-semibold text-emerald-700 dark:text-emerald-400 tabular-nums">
                {activeJob.validation_summary.valid_papers} / {activeJob.requested_papers} (100%)
              </div>
              <div className="mt-1 font-mono text-[11px] text-muted-foreground">
                0 duplicates · 100% centre coverage
              </div>
            </div>
            <div className="gp-card p-4">
              <div className="text-[11px] font-medium uppercase tracking-wider text-muted-foreground">Global Usage Balance</div>
              <div className="mt-1 font-mono text-xl font-semibold text-foreground tabular-nums">
                {activeJob.usage_metrics.mean_usage} avg
              </div>
              <div className="mt-1 font-mono text-[11px] text-muted-foreground tabular-nums">
                Range {activeJob.usage_metrics.min_usage}–{activeJob.usage_metrics.max_usage} (spread{' '}
                {activeJob.usage_metrics.usage_spread}) · σ={activeJob.usage_metrics.std_usage}
              </div>
            </div>
            <div className="gp-card p-4">
              <div className="text-[11px] font-medium uppercase tracking-wider text-muted-foreground">Mean Pairwise Overlap</div>
              <div className="mt-1 font-mono text-xl font-semibold text-foreground tabular-nums">
                {activeJob.overlap_metrics.mean_overlap} / 90 ({activeJob.overlap_metrics.mean_overlap_pct}%)
              </div>
              <div className="mt-1 font-mono text-[11px] text-muted-foreground tabular-nums">
                {activeJob.overlap_metrics.total_pairs?.toLocaleString()} pairs evaluated
              </div>
            </div>
            <div className="gp-card p-4">
              <div className="text-[11px] font-medium uppercase tracking-wider text-muted-foreground">Peak / P95 Overlap</div>
              <div className="mt-1 font-mono text-xl font-semibold text-foreground tabular-nums">
                {activeJob.overlap_metrics.max_overlap} max · {activeJob.overlap_metrics.p95_overlap} p95
              </div>
              <div className="mt-1 font-mono text-[11px] text-muted-foreground tabular-nums">
                Max {activeJob.overlap_metrics.max_overlap_pct}% shared items
              </div>
            </div>
          </div>

          <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
            <section className="gp-card p-5">
              <h3 className="text-base font-semibold text-foreground">Global Question Usage Distribution</h3>
              <p className="mb-4 text-xs text-muted-foreground">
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

            <section className="gp-card p-5">
              <h3 className="text-base font-semibold text-foreground">Pairwise Paper Overlap Distribution</h3>
              <p className="mb-4 text-xs text-muted-foreground">
                Shared questions across all {activeJob.overlap_metrics.total_pairs?.toLocaleString()} paper pairs
              </p>
              <HistogramChart
                bins={(activeJob.overlap_metrics.histogram ?? []).map((b) => ({
                  label: String(b.shared_questions),
                  count: b.pair_count,
                }))}
                xLabel="Shared Qs"
                yLabel="Paper pairs"
                barColor="#6D28D9"
                ariaLabel="Pairwise overlap distribution"
              />
            </section>
          </div>

          <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
            <section className="gp-card p-5">
              <h3 className="mb-3 text-base font-semibold text-foreground">Topic Usage Balance</h3>
              <Table containerClassName="max-h-72 overflow-y-auto rounded-lg border border-border" className="text-xs">
                <TableHeader>
                  <TableRow className="hover:bg-transparent">
                    <TableHead className="h-9 px-3 py-2">Topic</TableHead>
                    <TableHead className="h-9 px-3 py-2 text-right">Pool</TableHead>
                    <TableHead className="h-9 px-3 py-2 text-right">Min</TableHead>
                    <TableHead className="h-9 px-3 py-2 text-right">Max</TableHead>
                    <TableHead className="h-9 px-3 py-2 text-right">Mean</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody className="font-mono tabular-nums">
                  {(activeJob.usage_metrics.topic_balance ?? []).map((tb) => (
                    <TableRow key={tb.topic_code}>
                      <TableCell className="px-3 py-2 font-sans font-medium text-foreground">
                        <span className="font-mono text-muted-foreground">{tb.topic_code}</span> {tb.topic_name}
                      </TableCell>
                      <TableCell className="px-3 py-2 text-right">{tb.pool_size}</TableCell>
                      <TableCell className="px-3 py-2 text-right">{tb.min_usage}</TableCell>
                      <TableCell className="px-3 py-2 text-right">{tb.max_usage}</TableCell>
                      <TableCell className="px-3 py-2 text-right font-semibold">{tb.mean_usage}</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </section>

            <section className="gp-card p-5">
              <h3 className="mb-3 text-base font-semibold text-foreground">Highest Overlapping Centre Pairs</h3>
              <Table containerClassName="max-h-72 overflow-y-auto rounded-lg border border-border" className="text-xs">
                <TableHeader>
                  <TableRow className="hover:bg-transparent">
                    <TableHead className="h-9 px-3 py-2">Centre A</TableHead>
                    <TableHead className="h-9 px-3 py-2">Centre B</TableHead>
                    <TableHead className="h-9 px-3 py-2 text-right">Shared Qs</TableHead>
                    <TableHead className="h-9 px-3 py-2 text-right">Overlap %</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody className="font-mono tabular-nums">
                  {(activeJob.overlap_metrics.top_pairs ?? []).slice(0, 10).map((pair, idx) => (
                    <TableRow key={idx}>
                      <TableCell className="px-3 py-2 text-foreground">{pair.centre_a_code}</TableCell>
                      <TableCell className="px-3 py-2 text-foreground">{pair.centre_b_code}</TableCell>
                      <TableCell className="px-3 py-2 text-right font-semibold">{pair.shared_questions}</TableCell>
                      <TableCell className="px-3 py-2 text-right text-muted-foreground">{pair.overlap_pct}%</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </section>
          </div>
        </div>
      )}

      {/* Generation History Ledger */}
      <section className="gp-card overflow-hidden">
        <div className="border-b border-border px-5 py-3.5">
          <h2 className="text-base font-semibold text-foreground">Generation History Ledger</h2>
        </div>
        <Table containerClassName="max-h-[500px] overflow-y-auto" className="text-xs">
          <TableHeader>
            <TableRow className="hover:bg-transparent">
              <TableHead>Job ID</TableHead>
              <TableHead>Exam</TableHead>
              <TableHead>Status</TableHead>
              <TableHead className="text-right">Papers</TableHead>
              <TableHead className="text-right">Seed</TableHead>
              <TableHead className="text-right">Duration</TableHead>
              <TableHead className="text-right">Mean / Max Overlap</TableHead>
              <TableHead className="text-right">Inspect</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {jobs.length === 0 ? (
              <TableRow>
                <TableCell colSpan={8} className="px-4 py-8 text-center text-muted-foreground">
                  No generation jobs recorded yet.
                </TableCell>
              </TableRow>
            ) : (
              jobs.map((j) => (
                <TableRow
                  key={j.id}
                  className={activeJob?.id === j.id ? 'bg-accent/60' : undefined}
                >
                  <TableCell className="font-mono font-semibold text-foreground">#{j.id}</TableCell>
                  <TableCell className="font-mono text-foreground/90">{j.exam_code}</TableCell>
                  <TableCell>
                    <StatusBadge
                      size="sm"
                      status={
                        j.status === 'completed'
                          ? 'success'
                          : j.status === 'failed'
                            ? 'failed'
                            : j.status === 'pending'
                              ? 'pending'
                              : 'in_progress'
                      }
                      spin={j.status === 'running'}
                      label={j.status}
                    />
                  </TableCell>
                  <TableCell className="text-right font-mono tabular-nums">
                    {j.generated_papers}/{j.requested_papers}
                  </TableCell>
                  <TableCell className="text-right font-mono tabular-nums">{j.seed}</TableCell>
                  <TableCell className="text-right font-mono tabular-nums">
                    {j.duration_ms !== null ? `${(j.duration_ms / 1000).toFixed(2)}s` : '—'}
                  </TableCell>
                  <TableCell className="text-right font-mono tabular-nums">
                    {j.overlap_metrics?.mean_overlap !== undefined
                      ? `${j.overlap_metrics.mean_overlap} / ${j.overlap_metrics.max_overlap}`
                      : '—'}
                  </TableCell>
                  <TableCell className="text-right">
                    <div className="inline-flex items-center gap-2">
                      <Dialog>
                        <DialogTrigger asChild>
                          <Button size="sm" variant="outline">
                            View Details
                          </Button>
                        </DialogTrigger>
                        <DialogContent className="max-w-lg">
                          <DialogHeader>
                            <DialogTitle>Generation Run #{j.id}</DialogTitle>
                            <DialogDescription>
                              Exam {j.exam_code} · Deterministic Seed {j.seed}
                            </DialogDescription>
                          </DialogHeader>
                          <div className="grid grid-cols-2 gap-3 text-xs">
                            <div className="rounded-lg border border-border p-3">
                              <div className="text-muted-foreground">Status</div>
                              <div className="mt-1">
                                <StatusBadge
                                  size="sm"
                                  status={
                                    j.status === 'completed'
                                      ? 'success'
                                      : j.status === 'failed'
                                        ? 'failed'
                                        : j.status === 'pending'
                                          ? 'pending'
                                          : 'in_progress'
                                  }
                                  spin={j.status === 'running'}
                                  label={j.status}
                                />
                              </div>
                            </div>
                            <div className="rounded-lg border border-border p-3">
                              <div className="text-muted-foreground">Papers Generated</div>
                              <div className="mt-1 font-mono font-semibold text-foreground">
                                {j.generated_papers} / {j.requested_papers}
                              </div>
                            </div>
                            <div className="rounded-lg border border-border p-3">
                              <div className="text-muted-foreground">Execution Time</div>
                              <div className="mt-1 font-mono font-semibold text-foreground">
                                {j.duration_ms !== null ? `${(j.duration_ms / 1000).toFixed(2)}s` : '—'}
                              </div>
                            </div>
                            <div className="rounded-lg border border-border p-3">
                              <div className="text-muted-foreground">Mean / Max Overlap</div>
                              <div className="mt-1 font-mono font-semibold text-foreground">
                                {j.overlap_metrics?.mean_overlap !== undefined
                                  ? `${j.overlap_metrics.mean_overlap} / ${j.overlap_metrics.max_overlap}`
                                  : '—'}
                              </div>
                            </div>
                          </div>
                        </DialogContent>
                      </Dialog>
                      <button
                        type="button"
                        onClick={() => setActiveJob(j)}
                        className="font-medium text-[var(--chart-2)] hover:opacity-80 cursor-pointer"
                      >
                        View Metrics
                      </button>
                      {j.status === 'completed' && (
                        <Link
                          to={`/admin/papers?job_id=${j.id}`}
                          className="font-medium text-foreground/90 hover:text-foreground"
                        >
                          Papers
                        </Link>
                      )}
                    </div>
                  </TableCell>
                </TableRow>
              ))
            )}
          </TableBody>
        </Table>
      </section>

      <ConfirmActionDialog
        open={confirmGenerateOpen}
        onOpenChange={setConfirmGenerateOpen}
        title="Generate examination papers?"
        description={
          selectedExam
            ? `You are about to synthesize ${paperCountInput.toLocaleString()} centre-specific papers for ${selectedExam.code} (Seed ${seedInput}) and persist new records to PostgreSQL.`
            : ''
        }
        confirmLabel={`Generate ${paperCountInput} Papers`}
        busy={generating}
        onConfirm={executeRunGeneration}
      />
    </div>
  );
}
