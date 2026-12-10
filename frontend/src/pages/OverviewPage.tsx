import { useState } from 'react';
import { Link } from 'react-router-dom';
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  Database,
  Play,
  RefreshCw,
} from 'lucide-react';
import { api } from '../api/client';
import { HistogramChart, TopicDistributionChart } from '../components/Charts';
import { StatusBadge } from '../components/StatusBadge';
import type { DashboardOverview } from '../types/api';

interface OverviewPageProps {
  overview: DashboardOverview | null;
  loading: boolean;
  error: string | null;
  onRefresh: () => Promise<void>;
}

export function OverviewPage({ overview, loading, error, onRefresh }: OverviewPageProps) {
  const [seeding, setSeeding] = useState(false);
  const [seedError, setSeedError] = useState<string | null>(null);

  const handleSeed = async (reset = false) => {
    setSeeding(true);
    setSeedError(null);
    try {
      await api.seedBenchmark(reset);
      await onRefresh();
    } catch (err) {
      setSeedError(err instanceof Error ? err.message : 'Failed to initialize benchmark bank.');
    } finally {
      setSeeding(false);
    }
  };

  if (loading && !overview) {
    return (
      <div className="space-y-6">
        <div className="h-8 w-64 animate-pulse rounded bg-slate-200" />
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {[1, 2, 3, 4].map((i) => (
            <div key={i} className="h-28 animate-pulse rounded-lg border border-slate-200 bg-white" />
          ))}
        </div>
        <div className="h-80 animate-pulse rounded-lg border border-slate-200 bg-white" />
      </div>
    );
  }

  if (error) {
    return (
      <div className="rounded-lg border border-red-200 bg-red-50 p-6 text-sm text-red-900">
        <div className="flex items-start justify-between gap-4">
          <div>
            <h2 className="font-semibold">Unable to load Paper Factory overview</h2>
            <p className="mt-1 text-red-700">{error}</p>
          </div>
          <button
            type="button"
            onClick={() => void onRefresh()}
            className="inline-flex items-center gap-1.5 rounded-md border border-red-300 bg-white px-3 py-1.5 text-xs font-medium text-red-800 hover:bg-red-50 cursor-pointer"
          >
            <RefreshCw className="h-3.5 w-3.5" />
            Retry
          </button>
        </div>
      </div>
    );
  }

  if (!overview) return null;

  const { bank_totals, difficulty_distribution, topic_stats, active_exam, latest_job, validation_snapshot } =
    overview;
  const isEmptyBank = bank_totals.total_questions === 0;

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-slate-900">
            Paper Factory Control Overview
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Real-time question bank inventory, hard-constraint readiness, and centre-paper production ledger.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2.5">
          <button
            type="button"
            onClick={() => void onRefresh()}
            className="inline-flex items-center gap-1.5 rounded-md border border-slate-300 bg-white px-3 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50 cursor-pointer"
          >
            <RefreshCw className="h-3.5 w-3.5" />
            Refresh
          </button>
          <Link
            to="/admin/factory"
            className="inline-flex items-center gap-1.5 rounded-md bg-[#0D1B2A] px-3.5 py-2 text-xs font-medium text-white hover:bg-[#192D45]"
          >
            <Play className="h-3.5 w-3.5" />
            Open Paper Factory
          </Link>
        </div>
      </div>

      {seedError && (
        <div className="rounded-md border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800">
          {seedError}
        </div>
      )}

      {isEmptyBank && (
        <section className="rounded-lg border border-blue-200 bg-white p-6">
          <div className="flex flex-col gap-4 md:flex-row md:items-center md:justify-between">
            <div className="max-w-2xl">
              <div className="flex items-center gap-2 text-sm font-semibold text-slate-900">
                <Database className="h-4 w-4 text-blue-700" aria-hidden="true" />
                Initialize the 3,000-Question Benchmark Bank
              </div>
              <p className="mt-1.5 text-sm text-slate-600">
                PostgreSQL schema is active and empty. Load the canonical Ghost Paper 2.0 dataset
                (3,000 questions, 10 topics, 40 setters at 75 items each, 500 examination centres,
                and the 90-mark exam blueprint) or import custom CSV/JSON batches under Question Bank.
              </p>
            </div>
            <button
              type="button"
              disabled={seeding}
              onClick={() => void handleSeed(false)}
              className="inline-flex shrink-0 items-center gap-2 rounded-md bg-blue-700 px-4 py-2.5 text-sm font-medium text-white hover:bg-blue-800 disabled:opacity-60 cursor-pointer"
            >
              <Database className="h-4 w-4" />
              {seeding ? 'Loading 3,000 Questions...' : 'Load Benchmark Bank (3,000 Q)'}
            </button>
          </div>
        </section>
      )}

      {/* 4-Column KPI Ledger */}
      <section className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4" aria-label="Key Bank Metrics">
        <div className="rounded-lg border border-[#E2E8F0] bg-white p-5">
          <div className="text-xs font-medium text-slate-500">Active Question Bank</div>
          <div className="mt-2 flex items-baseline justify-between">
            <span className="font-mono text-2xl font-semibold text-slate-900 tabular-nums">
              {bank_totals.active_questions.toLocaleString()}
            </span>
            <span className="font-mono text-xs text-slate-500 tabular-nums">
              / {bank_totals.total_questions.toLocaleString()} total
            </span>
          </div>
          <div className="mt-3 flex items-center gap-3 border-t border-slate-100 pt-2.5 font-mono text-[11px] text-slate-600 tabular-nums">
            <span>{difficulty_distribution.easy} Easy</span>
            <span>·</span>
            <span>{difficulty_distribution.medium} Med</span>
            <span>·</span>
            <span>{difficulty_distribution.hard} Hard</span>
          </div>
        </div>

        <div className="rounded-lg border border-[#E2E8F0] bg-white p-5">
          <div className="text-xs font-medium text-slate-500">Topics &amp; Authoring Setters</div>
          <div className="mt-2 flex items-baseline justify-between">
            <span className="font-mono text-2xl font-semibold text-slate-900 tabular-nums">
              {bank_totals.active_topics} Topics
            </span>
            <span className="font-mono text-sm font-medium text-slate-700 tabular-nums">
              {bank_totals.active_setters} Setters
            </span>
          </div>
          <div className="mt-3 border-t border-slate-100 pt-2.5 text-xs text-slate-600 tabular-nums">
            {active_exam
              ? `${active_exam.questions_per_topic}/topic · max ${active_exam.max_per_setter}/setter`
              : 'No exam blueprint active'}
          </div>
        </div>

        <div className="rounded-lg border border-[#E2E8F0] bg-white p-5">
          <div className="text-xs font-medium text-slate-500">Examination Centres</div>
          <div className="mt-2 flex items-baseline justify-between">
            <span className="font-mono text-2xl font-semibold text-slate-900 tabular-nums">
              {bank_totals.active_centres.toLocaleString()}
            </span>
            <span className="font-mono text-xs text-slate-500 tabular-nums">
              {bank_totals.active_papers.toLocaleString()} papers built
            </span>
          </div>
          <div className="mt-3 border-t border-slate-100 pt-2.5 text-xs text-slate-600 tabular-nums">
            {active_exam
              ? `Target ${active_exam.target_centres} centres · ${active_exam.total_marks} marks`
              : 'Awaiting blueprint'}
          </div>
        </div>

        <div className="rounded-lg border border-[#E2E8F0] bg-white p-5">
          <div className="text-xs font-medium text-slate-500">Latest Factory Run</div>
          <div className="mt-2 flex items-center justify-between">
            <span className="font-mono text-2xl font-semibold text-slate-900 tabular-nums">
              {latest_job ? `${latest_job.generated_papers}/${latest_job.requested_papers}` : '—'}
            </span>
            {latest_job ? (
              <StatusBadge
                label={latest_job.status}
                tone={
                  latest_job.status === 'completed'
                    ? 'pass'
                    : latest_job.status === 'failed'
                      ? 'fail'
                      : 'info'
                }
              />
            ) : (
              <StatusBadge label="No Runs" tone="neutral" />
            )}
          </div>
          <div className="mt-3 border-t border-slate-100 pt-2.5 font-mono text-[11px] text-slate-600 tabular-nums">
            {latest_job?.overlap_metrics?.mean_overlap !== undefined
              ? `Mean overlap ${latest_job.overlap_metrics.mean_overlap}/90 · Max ${latest_job.overlap_metrics.max_overlap}`
              : 'Run Paper Factory to measure overlap'}
          </div>
        </div>
      </section>

      {/* Main Analytics Split */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        <section className="rounded-lg border border-[#E2E8F0] bg-white p-5 lg:col-span-7">
          <div className="mb-4 flex items-center justify-between">
            <div>
              <h2 className="text-base font-semibold text-slate-900">Topic Inventory &amp; Difficulty Mix</h2>
              <p className="text-xs text-slate-500">Active question capacity across syllabus topics</p>
            </div>
            <Link
              to="/admin/topics"
              className="inline-flex items-center gap-1 text-xs font-medium text-blue-700 hover:text-blue-900"
            >
              Manage topics
              <ArrowRight className="h-3.5 w-3.5" />
            </Link>
          </div>
          <TopicDistributionChart data={topic_stats} />
        </section>

        <section className="rounded-lg border border-[#E2E8F0] bg-white p-5 lg:col-span-5">
          <div className="mb-4 flex items-center justify-between">
            <div>
              <h2 className="text-base font-semibold text-slate-900">Pre-Flight Constraint Check</h2>
              <p className="text-xs text-slate-500">
                {active_exam ? `Blueprint: ${active_exam.code}` : 'No exam selected'}
              </p>
            </div>
            {validation_snapshot && (
              <StatusBadge
                label={validation_snapshot.is_valid ? 'Valid' : 'Blocked'}
                tone={validation_snapshot.is_valid ? 'pass' : 'fail'}
              />
            )}
          </div>

          {validation_snapshot ? (
            <div className="space-y-4">
              <dl className="grid grid-cols-2 gap-3 rounded-md border border-slate-100 bg-slate-50/70 p-3 text-xs">
                <div>
                  <dt className="text-slate-500">Eligible Questions</dt>
                  <dd className="mt-0.5 font-mono font-semibold text-slate-900 tabular-nums">
                    {validation_snapshot.summary.eligible_questions.toLocaleString()}
                  </dd>
                </div>
                <div>
                  <dt className="text-slate-500">Setter Cap Capacity</dt>
                  <dd className="mt-0.5 font-mono font-semibold text-slate-900 tabular-nums">
                    {validation_snapshot.summary.setter_effective_capacity} /{' '}
                    {active_exam?.total_questions ?? 90}
                  </dd>
                </div>
                <div>
                  <dt className="text-slate-500">Active Centres</dt>
                  <dd className="mt-0.5 font-mono font-semibold text-slate-900 tabular-nums">
                    {validation_snapshot.summary.active_centres} /{' '}
                    {validation_snapshot.summary.requested_papers}
                  </dd>
                </div>
                <div>
                  <dt className="text-slate-500">Active Topics</dt>
                  <dd className="mt-0.5 font-mono font-semibold text-slate-900 tabular-nums">
                    {validation_snapshot.summary.active_topics}
                  </dd>
                </div>
              </dl>

              {validation_snapshot.issues.length === 0 ? (
                <div className="flex items-start gap-2.5 rounded-md border border-emerald-200 bg-emerald-50 p-3 text-xs text-emerald-900">
                  <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-700" aria-hidden="true" />
                  <div>
                    <div className="font-medium">All hard &amp; soft constraints satisfied</div>
                    <p className="mt-0.5 text-emerald-800">
                      Question bank satisfies topic quotas, setter caps, difficulty targets, and centre capacity.
                    </p>
                  </div>
                </div>
              ) : (
                <ul className="space-y-2">
                  {validation_snapshot.issues.map((issue) => (
                    <li
                      key={issue.code + issue.message}
                      className={`flex items-start gap-2 rounded-md border p-2.5 text-xs ${
                        issue.severity === 'error'
                          ? 'border-red-200 bg-red-50 text-red-900'
                          : 'border-amber-200 bg-amber-50 text-amber-900'
                      }`}
                    >
                      <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                      <div>
                        <div className="font-medium">{issue.message}</div>
                        {issue.remediation && <div className="mt-0.5 opacity-85">{issue.remediation}</div>}
                      </div>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          ) : (
            <p className="text-sm text-slate-500">Create an exam configuration to run validation.</p>
          )}
        </section>
      </div>

      {/* Latest Run Overlap & Usage Histograms (if a completed job exists) */}
      {latest_job && latest_job.status === 'completed' && (
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
          <section className="rounded-lg border border-[#E2E8F0] bg-white p-5">
            <div className="mb-3 flex items-center justify-between">
              <div>
                <h2 className="text-base font-semibold text-slate-900">Global Question Usage Balance</h2>
                <p className="text-xs text-slate-500 tabular-nums">
                  Mean {latest_job.usage_metrics.mean_usage} uses · Range{' '}
                  {latest_job.usage_metrics.min_usage}–{latest_job.usage_metrics.max_usage} · Unused{' '}
                  {latest_job.usage_metrics.unused_count}
                </p>
              </div>
              <Link
                to="/admin/factory"
                className="text-xs font-medium text-blue-700 hover:text-blue-900"
              >
                Full report
              </Link>
            </div>
            <HistogramChart
              bins={(latest_job.usage_metrics.histogram ?? []).map((b) => ({
                label: String(b.usage_count),
                count: b.question_count,
              }))}
              xLabel="Usage count"
              yLabel="Questions"
              barColor="#047857"
              ariaLabel="Global question usage distribution histogram"
            />
          </section>

          <section className="rounded-lg border border-[#E2E8F0] bg-white p-5">
            <div className="mb-3 flex items-center justify-between">
              <div>
                <h2 className="text-base font-semibold text-slate-900">Pairwise Paper Overlap</h2>
                <p className="text-xs text-slate-500 tabular-nums">
                  {latest_job.overlap_metrics.total_pairs?.toLocaleString()} pairs · Mean{' '}
                  {latest_job.overlap_metrics.mean_overlap} ({latest_job.overlap_metrics.mean_overlap_pct}%) · Max{' '}
                  {latest_job.overlap_metrics.max_overlap}
                </p>
              </div>
              <Link
                to="/admin/papers"
                className="text-xs font-medium text-blue-700 hover:text-blue-900"
              >
                Explore papers
              </Link>
            </div>
            <HistogramChart
              bins={(latest_job.overlap_metrics.histogram ?? []).map((b) => ({
                label: String(b.shared_questions),
                count: b.pair_count,
              }))}
              xLabel="Shared questions"
              yLabel="Paper pairs"
              barColor="#1D4ED8"
              ariaLabel="Pairwise paper overlap distribution histogram"
            />
          </section>
        </div>
      )}
    </div>
  );
}
