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
import {
  AnimatedStatNumber,
  HistogramChart,
  TopicDistributionChart,
} from '../components/Charts';
import { StatusBadge } from '@/components/ui/status-badge';
import { StatsBento } from '@/components/ui/stats-bento';
import {
  CorbelPageHeader,
  CorbelSegmentedControl,
} from '@/components/ui/corbel-kit';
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
  const [histogramView, setHistogramView] = useState<'both' | 'usage' | 'overlap'>('both');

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
        <div className="h-8 w-64 animate-pulse rounded bg-muted" />
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {[1, 2, 3, 4].map((i) => (
            <div key={i} className="h-28 animate-pulse rounded-xl border border-border bg-card" />
          ))}
        </div>
        <div className="h-80 animate-pulse rounded-xl border border-border bg-card" />
      </div>
    );
  }

  if (error) {
    return (
      <div className="rounded-xl border border-destructive/30 bg-destructive/10 p-6 text-sm text-destructive">
        <div className="flex items-start justify-between gap-4">
          <div>
            <h2 className="font-semibold">Unable to load Paper Factory overview</h2>
            <p className="mt-1 text-destructive">{error}</p>
          </div>
          <button
            type="button"
            onClick={() => void onRefresh()}
            className="inline-flex items-center gap-1.5 rounded-lg border border-destructive/35 bg-card px-3 py-1.5 text-xs font-medium text-destructive hover:bg-destructive/10 cursor-pointer"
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
      <CorbelPageHeader
        eyebrow="Command & Inventory"
        title="Paper Factory Control Overview"
        description="Real-time question bank inventory, hard-constraint readiness, and centre-paper production ledger."
        actions={
          <>
            <button
              type="button"
              onClick={() => void onRefresh()}
              className="gp-btn-secondary px-3 py-2 text-xs cursor-pointer"
            >
              <RefreshCw className="h-3.5 w-3.5" />
              Refresh
            </button>
            <Link
              to="/admin/factory"
              className="gp-btn-primary px-3.5 py-2 text-xs"
            >
              <Play className="h-3.5 w-3.5" />
              Open Paper Factory
            </Link>
          </>
        }
      />

      {seedError && (
        <div className="rounded-lg border border-destructive/30 bg-destructive/10 px-4 py-3 text-sm text-destructive">
          {seedError}
        </div>
      )}

      {isEmptyBank && (
        <section className="rounded-xl border border-border bg-card p-6 shadow-[0_1px_2px_rgba(15,23,42,0.03)]">
          <div className="flex flex-col gap-4 md:flex-row md:items-center md:justify-between">
            <div className="max-w-2xl">
              <div className="flex items-center gap-2 text-sm font-semibold text-foreground">
                <Database className="h-4 w-4 text-[var(--chart-2)]" aria-hidden="true" />
                Initialize the 3,000-Question Benchmark Bank
              </div>
              <p className="mt-1.5 text-sm text-muted-foreground">
                PostgreSQL schema is active and empty. Load the canonical Ghost Paper 2.0 dataset
                (3,000 questions, 10 topics, 40 setters at 75 items each, 500 examination centres,
                and the 90-mark exam blueprint) or import custom CSV/JSON batches under Question Bank.
              </p>
            </div>
            <button
              type="button"
              disabled={seeding}
              onClick={() => void handleSeed(false)}
              className="gp-btn-primary shrink-0 px-4 py-2.5 text-sm cursor-pointer"
            >
              <Database className="h-4 w-4" />
              {seeding ? 'Loading 3,000 Questions...' : 'Load Benchmark Bank (3,000 Q)'}
            </button>
          </div>
        </section>
      )}

      {/* Asymmetric Stats Bento Overview */}
      <StatsBento
        bankTotals={bank_totals}
        difficultyDistribution={difficulty_distribution}
        activeExam={active_exam}
        latestJob={latest_job}
      />

      {/* Main Analytics Split */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        <section className="gp-card p-5 sm:p-6 lg:col-span-7">
          <div className="mb-4 flex flex-wrap items-start justify-between gap-2">
            <div>
              <h2 className="text-base font-semibold tracking-tight text-foreground">
                Topic-wise Difficulty Distribution
              </h2>
              <p className="mt-0.5 text-xs text-muted-foreground">
                Active question supply across syllabus topics
              </p>
            </div>
            <Link
              to="/admin/topics"
              className="inline-flex items-center gap-1 rounded-md px-2 py-1 text-xs font-medium text-[var(--chart-2)] transition-colors hover:bg-accent"
            >
              Manage topics
              <ArrowRight className="h-3.5 w-3.5" />
            </Link>
          </div>
          <TopicDistributionChart data={topic_stats} />
        </section>

        <section className="gp-card p-5 lg:col-span-5">
          <div className="mb-4 flex items-center justify-between">
            <div>
              <h2 className="text-base font-semibold text-foreground">Pre-Flight Constraint Check</h2>
              <p className="text-xs text-muted-foreground">
                {active_exam ? `Blueprint: ${active_exam.code}` : 'No exam selected'}
              </p>
            </div>
            {validation_snapshot && (
              <StatusBadge
                size="sm"
                status={validation_snapshot.is_valid ? 'success' : 'failed'}
                label={validation_snapshot.is_valid ? 'Valid' : 'Blocked'}
              />
            )}
          </div>

          {validation_snapshot ? (
            <div className="space-y-4">
              <dl className="grid grid-cols-2 gap-3 rounded-lg border border-border/70 bg-muted/60 p-3 text-xs">
                <div>
                  <dt className="text-muted-foreground">Eligible Questions</dt>
                  <dd className="mt-0.5 font-mono font-semibold text-foreground tabular-nums">
                    {validation_snapshot.summary.eligible_questions.toLocaleString()}
                  </dd>
                </div>
                <div>
                  <dt className="text-muted-foreground">Setter Cap Capacity</dt>
                  <dd className="mt-0.5 font-mono font-semibold text-foreground tabular-nums">
                    {validation_snapshot.summary.setter_effective_capacity} /{' '}
                    {active_exam?.total_questions ?? 90}
                  </dd>
                </div>
                <div>
                  <dt className="text-muted-foreground">Active Centres</dt>
                  <dd className="mt-0.5 font-mono font-semibold text-foreground tabular-nums">
                    {validation_snapshot.summary.active_centres} /{' '}
                    {validation_snapshot.summary.requested_papers}
                  </dd>
                </div>
                <div>
                  <dt className="text-muted-foreground">Active Topics</dt>
                  <dd className="mt-0.5 font-mono font-semibold text-foreground tabular-nums">
                    {validation_snapshot.summary.active_topics}
                  </dd>
                </div>
              </dl>

              {validation_snapshot.issues.length === 0 ? (
                <div className="flex items-start gap-2.5 rounded-lg border border-emerald-500/25 bg-emerald-500/10 p-3 text-xs text-emerald-700 dark:text-emerald-300">
                  <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-700 dark:text-emerald-400" aria-hidden="true" />
                  <div>
                    <div className="font-medium">All hard &amp; soft constraints satisfied</div>
                    <p className="mt-0.5 text-emerald-700 dark:text-emerald-300">
                      Question bank satisfies topic quotas, setter caps, difficulty targets, and centre capacity.
                    </p>
                  </div>
                </div>
              ) : (
                <ul className="space-y-2">
                  {validation_snapshot.issues.map((issue) => (
                    <li
                      key={issue.code + issue.message}
                      className={`flex items-start gap-2 rounded-lg border p-2.5 text-xs ${
                        issue.severity === 'error'
                          ? 'border-destructive/30 bg-destructive/10 text-destructive'
                          : 'border-amber-500/30 bg-amber-500/10 text-amber-700 dark:text-amber-300'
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
            <p className="text-sm text-muted-foreground">Create an exam configuration to run validation.</p>
          )}
        </section>
      </div>

      {/* Latest Run Overlap & Usage Histograms (if a completed job exists) */}
      {latest_job && latest_job.status === 'completed' && (
        <div className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h2 className="text-sm font-semibold text-foreground">Latest Generation Diagnostics</h2>
              <p className="text-xs text-muted-foreground">Distribution of question exposure and pairwise paper similarity</p>
            </div>
            <CorbelSegmentedControl
              ariaLabel="Select diagnostic chart view"
              size="sm"
              value={histogramView}
              onChange={setHistogramView}
              items={[
                { id: 'both', label: 'Both Charts' },
                { id: 'usage', label: 'Question Usage' },
                { id: 'overlap', label: 'Pairwise Overlap' },
              ]}
            />
          </div>

          <div
            className={`grid grid-cols-1 gap-6 ${
              histogramView === 'both' ? 'lg:grid-cols-2' : ''
            }`}
          >
            {histogramView !== 'overlap' && (
              <section className="gp-card p-5 sm:p-6">
                <div className="mb-4 flex flex-wrap items-start justify-between gap-3 border-b border-border/60 pb-3.5">
                  <div>
                    <h3 className="text-base font-semibold tracking-tight text-foreground">
                      Global Question Usage Balance
                    </h3>
                    <div className="mt-1.5 flex flex-wrap items-center gap-x-4 gap-y-1 font-mono text-xs text-muted-foreground tabular-nums">
                      <span>
                        Mean{' '}
                        <strong className="font-semibold text-foreground">
                          <AnimatedStatNumber value={latest_job.usage_metrics.mean_usage} />
                        </strong>{' '}
                        uses
                      </span>
                      <span className="text-border">·</span>
                      <span>
                        Range{' '}
                        <strong className="font-semibold text-foreground">
                          <AnimatedStatNumber value={latest_job.usage_metrics.min_usage} decimals={0} />–
                          <AnimatedStatNumber value={latest_job.usage_metrics.max_usage} decimals={0} />
                        </strong>
                      </span>
                      <span className="text-border">·</span>
                      <span>
                        Unused{' '}
                        <strong className="font-semibold text-foreground">
                          <AnimatedStatNumber value={latest_job.usage_metrics.unused_count} decimals={0} />
                        </strong>
                      </span>
                    </div>
                  </div>
                  <Link
                    to="/admin/factory"
                    className="inline-flex items-center gap-1 rounded-md px-2 py-1 text-xs font-medium text-[#0D9488] transition-colors hover:bg-accent"
                  >
                    Full report
                    <ArrowRight className="h-3.5 w-3.5" />
                  </Link>
                </div>
                <HistogramChart
                  bins={(latest_job.usage_metrics.histogram ?? []).map((b) => ({
                    label: String(b.usage_count),
                    count: b.question_count,
                  }))}
                  xLabel="Usage count"
                  yLabel="Questions"
                  tone="emerald"
                  ariaLabel="Global question usage distribution histogram"
                />
              </section>
            )}

            {histogramView !== 'usage' && (
              <section className="gp-card p-5 sm:p-6">
                <div className="mb-4 flex flex-wrap items-start justify-between gap-3 border-b border-border/60 pb-3.5">
                  <div>
                    <h3 className="text-base font-semibold tracking-tight text-foreground">
                      Pairwise Paper Overlap
                    </h3>
                    <div className="mt-1.5 flex flex-wrap items-center gap-x-4 gap-y-1 font-mono text-xs text-muted-foreground tabular-nums">
                      <span>
                        <strong className="font-semibold text-foreground">
                          <AnimatedStatNumber value={latest_job.overlap_metrics.total_pairs} decimals={0} />
                        </strong>{' '}
                        pairs
                      </span>
                      <span className="text-border">·</span>
                      <span>
                        Mean{' '}
                        <strong className="font-semibold text-foreground">
                          <AnimatedStatNumber value={latest_job.overlap_metrics.mean_overlap} />
                        </strong>{' '}
                        (
                        <AnimatedStatNumber
                          value={latest_job.overlap_metrics.mean_overlap_pct}
                          suffix="%"
                        />
                        )
                      </span>
                      <span className="text-border">·</span>
                      <span>
                        Max{' '}
                        <strong className="font-semibold text-foreground">
                          <AnimatedStatNumber value={latest_job.overlap_metrics.max_overlap} decimals={0} />
                        </strong>
                      </span>
                    </div>
                  </div>
                  <Link
                    to="/admin/papers"
                    className="inline-flex items-center gap-1 rounded-md px-2 py-1 text-xs font-medium text-[#7C3AED] transition-colors hover:bg-accent"
                  >
                    Explore papers
                    <ArrowRight className="h-3.5 w-3.5" />
                  </Link>
                </div>
                <HistogramChart
                  bins={(latest_job.overlap_metrics.histogram ?? []).map((b) => ({
                    label: String(b.shared_questions),
                    count: b.pair_count,
                  }))}
                  xLabel="Shared questions"
                  yLabel="Paper pairs"
                  tone="violet"
                  ariaLabel="Pairwise paper overlap distribution histogram"
                />
              </section>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
