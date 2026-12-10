'use client';

import { Building2, Layers, Users } from 'lucide-react';
import { StatusBadge, type StatusVariant } from '@/components/ui/status-badge';
import { cn } from '@/lib/utils';
import type { DashboardOverview, Exam, GenerationJob } from '@/types/api';

export interface StatsBentoProps {
  bankTotals: DashboardOverview['bank_totals'];
  difficultyDistribution: DashboardOverview['difficulty_distribution'];
  activeExam: Exam | null;
  latestJob: GenerationJob | null;
  className?: string;
}

function getJobBadgeVariant(status: string): StatusVariant {
  if (status === 'completed') return 'success';
  if (status === 'failed') return 'failed';
  if (status === 'pending') return 'pending';
  return 'in_progress';
}

export function StatsBento({
  bankTotals,
  difficultyDistribution,
  activeExam,
  latestJob,
  className,
}: StatsBentoProps) {
  const totalDifficulty =
    difficultyDistribution.easy +
    difficultyDistribution.medium +
    difficultyDistribution.hard;
  const easyPct = totalDifficulty > 0 ? (difficultyDistribution.easy / totalDifficulty) * 100 : 0;
  const medPct = totalDifficulty > 0 ? (difficultyDistribution.medium / totalDifficulty) * 100 : 0;
  const hardPct = totalDifficulty > 0 ? (difficultyDistribution.hard / totalDifficulty) * 100 : 0;

  const jobProgressPct = latestJob
    ? Math.max(0, Math.min(100, latestJob.progress_pct))
    : 0;

  return (
    <section
      aria-label="Key Bank and Factory Metrics"
      className={cn(
        'grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-12 lg:grid-rows-2',
        className,
      )}
    >
      {/* Primary Bento: Active Question Bank, Totals, Topics & Difficulty Mix */}
      <div className="relative flex flex-col justify-between overflow-hidden rounded-xl border border-border bg-primary p-6 text-primary-foreground shadow-xs sm:col-span-2 lg:col-span-6 lg:row-span-2 sm:p-7">
        <div
          aria-hidden="true"
          className="pointer-events-none absolute inset-0 bg-[repeating-linear-gradient(45deg,currentColor_0px_1px,transparent_1px_12px)] opacity-[0.06] mask-[radial-gradient(ellipse_80%_65%_at_100%_0%,#000_55%,transparent_105%)]"
        />

        <div className="relative flex items-start justify-between gap-3">
          <div>
            <span className="inline-flex items-center gap-1.5 rounded-full bg-primary-foreground/10 px-3 py-1 text-[11px] font-medium uppercase tracking-[0.12em] text-primary-foreground/85">
              Active Question Bank
            </span>
            <div className="mt-5 flex flex-wrap items-baseline gap-x-3 gap-y-1">
              <h2 className="font-mono text-4xl font-semibold tracking-tight text-primary-foreground tabular-nums sm:text-5xl">
                {bankTotals.active_questions.toLocaleString()}
              </h2>
              <span className="font-mono text-sm text-primary-foreground/70 tabular-nums">
                / {bankTotals.total_questions.toLocaleString()} total
              </span>
            </div>
          </div>

          <div className="inline-flex items-center gap-1.5 rounded-lg border border-primary-foreground/15 bg-primary-foreground/10 px-3 py-1.5 text-xs text-primary-foreground tabular-nums">
            <Layers className="h-3.5 w-3.5" aria-hidden="true" />
            <span className="font-mono font-medium">{bankTotals.active_topics} Topics</span>
          </div>
        </div>

        <div className="relative mt-6 space-y-3 border-t border-primary-foreground/15 pt-4">
          <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
            <span className="font-medium text-primary-foreground/85">Difficulty Distribution</span>
            <div className="flex flex-wrap items-center gap-3 font-mono text-[11px] text-primary-foreground/85 tabular-nums">
              <span className="inline-flex items-center gap-1.5">
                <span className="h-2 w-2 rounded-full bg-[var(--chart-1)]" aria-hidden="true" />
                {difficultyDistribution.easy.toLocaleString()} Easy
              </span>
              <span className="inline-flex items-center gap-1.5">
                <span className="h-2 w-2 rounded-full bg-[var(--chart-2)]" aria-hidden="true" />
                {difficultyDistribution.medium.toLocaleString()} Med
              </span>
              <span className="inline-flex items-center gap-1.5">
                <span className="h-2 w-2 rounded-full bg-[var(--chart-3)]" aria-hidden="true" />
                {difficultyDistribution.hard.toLocaleString()} Hard
              </span>
            </div>
          </div>

          <div
            className="flex h-2 w-full overflow-hidden rounded-full bg-primary-foreground/15"
            role="img"
            aria-label={`Difficulty mix: ${difficultyDistribution.easy} easy, ${difficultyDistribution.medium} medium, ${difficultyDistribution.hard} hard`}
          >
            {easyPct > 0 && (
              <div
                className="h-full bg-[var(--chart-1)]"
                style={{ width: `${easyPct}%` }}
              />
            )}
            {medPct > 0 && (
              <div
                className="h-full bg-[var(--chart-2)]"
                style={{ width: `${medPct}%` }}
              />
            )}
            {hardPct > 0 && (
              <div
                className="h-full bg-[var(--chart-3)]"
                style={{ width: `${hardPct}%` }}
              />
            )}
          </div>

          <p className="text-xs text-primary-foreground/75 tabular-nums">
            {activeExam
              ? `Blueprint ${activeExam.code}: ${activeExam.questions_per_topic} questions/topic · ${activeExam.total_questions} questions · ${activeExam.total_marks} marks`
              : 'Configure an examination blueprint to enforce per-topic and setter quotas.'}
          </p>
        </div>
      </div>

      {/* Secondary Bento A: Latest Paper Factory Run & Completion Status */}
      <div className="flex flex-col justify-between gap-4 rounded-xl border border-border bg-muted p-5 text-foreground sm:col-span-2 lg:col-span-6 sm:p-6">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <p className="text-[11px] font-medium uppercase tracking-[0.12em] text-muted-foreground">
              Latest Paper Factory Run
            </p>
            <div className="mt-1.5 flex items-baseline gap-2.5">
              <span className="font-mono text-2xl font-semibold tracking-tight text-foreground tabular-nums sm:text-3xl">
                {latestJob
                  ? `${latestJob.generated_papers.toLocaleString()} / ${latestJob.requested_papers.toLocaleString()}`
                  : '—'}
              </span>
              {latestJob && (
                <span className="text-xs text-muted-foreground">papers generated</span>
              )}
            </div>
          </div>

          {latestJob ? (
            <StatusBadge
              status={getJobBadgeVariant(latestJob.status)}
              spin={latestJob.status === 'running'}
              label={latestJob.status}
            />
          ) : (
            <StatusBadge status="expired" label="No Runs" />
          )}
        </div>

        <div className="space-y-2">
          <div className="h-1.5 w-full overflow-hidden rounded-full bg-border">
            <div
              className="h-full rounded-full bg-[var(--chart-2)] transition-[width] duration-300"
              style={{ width: `${jobProgressPct}%` }}
            />
          </div>
          <div className="flex flex-wrap items-center justify-between gap-2 font-mono text-[11px] text-muted-foreground tabular-nums">
            <span>
              {latestJob
                ? `${jobProgressPct.toFixed(0)}% complete · Job #${latestJob.id}`
                : 'No generation job executed yet'}
            </span>
            <span>
              {latestJob?.overlap_metrics?.mean_overlap !== undefined
                ? `Mean overlap ${latestJob.overlap_metrics.mean_overlap}/90 · Max ${latestJob.overlap_metrics.max_overlap}`
                : 'Awaiting overlap metrics'}
            </span>
          </div>
        </div>
      </div>

      {/* Tertiary Bento B: Active Setters */}
      <div className="flex flex-col justify-between rounded-xl border border-border bg-card p-5 text-card-foreground sm:col-span-1 lg:col-span-2">
        <div className="flex items-center justify-between gap-2">
          <p className="text-[11px] font-medium uppercase tracking-[0.12em] text-muted-foreground">
            Setters
          </p>
          <Users className="h-4 w-4 text-muted-foreground" aria-hidden="true" />
        </div>
        <div className="my-2">
          <p className="font-mono text-2xl font-semibold tracking-tight text-card-foreground tabular-nums">
            {bankTotals.active_setters.toLocaleString()}
          </p>
          <p className="mt-0.5 text-xs text-muted-foreground">Active authors</p>
        </div>
        <div className="border-t border-border pt-2.5 font-mono text-[11px] text-muted-foreground tabular-nums">
          {activeExam ? `Max ${activeExam.max_per_setter} / paper` : 'Setter cap ready'}
        </div>
      </div>

      {/* Tertiary Bento C: Examination Centres & Papers Built */}
      <div className="flex flex-col justify-between rounded-xl border border-border bg-muted p-5 text-foreground sm:col-span-1 lg:col-span-4">
        <div className="flex items-start justify-between gap-3">
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg border border-border bg-card text-foreground shadow-xs">
              <Building2 className="h-5 w-5" aria-hidden="true" />
            </div>
            <div>
              <p className="text-[11px] font-medium uppercase tracking-[0.12em] text-muted-foreground">
                Examination Centres
              </p>
              <p className="mt-0.5 font-mono text-2xl font-semibold tracking-tight text-foreground tabular-nums">
                {bankTotals.active_centres.toLocaleString()}
              </p>
            </div>
          </div>
          <span className="rounded-full bg-card px-2.5 py-1 font-mono text-[11px] font-medium text-muted-foreground ring-1 ring-border tabular-nums">
            {bankTotals.active_papers.toLocaleString()} built
          </span>
        </div>

        <div className="mt-3 border-t border-border pt-2.5 text-xs text-muted-foreground tabular-nums">
          {activeExam
            ? `Target ${activeExam.target_centres.toLocaleString()} centres · ${activeExam.total_marks} marks per paper`
            : 'No exam blueprint active'}
        </div>
      </div>
    </section>
  );
}

export default StatsBento;
