import { useCallback, useEffect, useState } from 'react';
import { Activity, AlertTriangle, CheckCircle2, RefreshCw } from 'lucide-react';
import { api } from '../api/client';
import { CorbelMetricCard, CorbelPageHeader } from '@/components/ui/corbel-kit';
import { StatusBadge } from '@/components/ui/status-badge';
import { Button } from '@/components/ui/button';
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table';
import type { PulseAnalysisRunItem } from '../types/api';

interface ExamOpt {
  id: number;
  code: string;
  title: string;
}

export function PulseAnalyticsPage() {
  const [exams, setExams] = useState<ExamOpt[]>([]);
  const [selectedExamId, setSelectedExamId] = useState<number | undefined>(undefined);
  const [runs, setRuns] = useState<PulseAnalysisRunItem[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [banner, setBanner] = useState<string | null>(null);

  const loadData = useCallback(async (examId?: number) => {
    setBusy(true);
    setError(null);
    try {
      const exList = await api.listTraceableExams();
      setExams(exList);
      const targetId = examId ?? selectedExamId ?? exList[0]?.id;
      if (targetId && targetId !== selectedExamId) setSelectedExamId(targetId);
      if (!targetId) {
        setRuns([]);
        return;
      }
      const rList = await api.listPulseRuns(targetId);
      setRuns(rList);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load VAYRON PULSE analytics.');
    } finally {
      setBusy(false);
    }
  }, [selectedExamId]);

  useEffect(() => {
    void loadData();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const latest = runs[0] ?? null;

  const handleRunPulse = async () => {
    if (!selectedExamId) return;
    setBusy(true);
    setError(null);
    setBanner(null);
    try {
      const res = await api.runPulseAnalysis(selectedExamId, true);
      setBanner(
        `Completed VAYRON PULSE run ${res.run_code}: ${res.submission_count} submissions, ${res.flagged_centres_count} advisory centre flags, ${res.flagged_pairs_count} collusion pairs.`
      );
      await loadData(selectedExamId);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to execute VAYRON PULSE analysis.');
    } finally {
      setBusy(false);
    }
  };

  const handleReviewFinding = async (findingId: number, decision: 'confirmed_review' | 'dismissed') => {
    setBusy(true);
    try {
      await api.reviewPulseFinding(
        findingId,
        decision,
        decision === 'confirmed_review' ? 'Escalated for human forensic review' : 'Dismissed statistical false positive'
      );
      await loadData(selectedExamId);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Review update failed.');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-6">
      <CorbelPageHeader
        eyebrow="Stage 3 · VAYRON PULSE"
        title="Post-Exam Statistical Cheating & Leak Analytics"
        description="3PL Item Response Theory calibration, response-time residual scoring, difficulty-adjusted centre comparison, and FDR-corrected wrong-answer collusion detection. Signals are advisory only."
        actions={
          <div className="flex items-center gap-2">
            <select
              value={selectedExamId ?? ''}
              onChange={(e) => {
                const nid = Number(e.target.value);
                setSelectedExamId(nid);
                void loadData(nid);
              }}
              className="rounded-lg border border-border bg-card px-3 py-1.5 text-xs text-foreground"
            >
              {exams.map((ex) => (
                <option key={ex.id} value={ex.id}>
                  {ex.code} — {ex.title}
                </option>
              ))}
            </select>
            <Button size="sm" variant="outline" disabled={busy} onClick={() => void loadData(selectedExamId)}>
              <RefreshCw className="h-3.5 w-3.5" />
              Refresh
            </Button>
            <Button size="sm" disabled={busy || !selectedExamId} onClick={() => void handleRunPulse()}>
              <Activity className="h-3.5 w-3.5" />
              Run PULSE Analysis
            </Button>
          </div>
        }
      />

      {error && (
        <div className="rounded-xl border border-destructive/30 bg-destructive/10 px-4 py-3 text-xs text-destructive">
          {error}
        </div>
      )}
      {banner && (
        <div className="rounded-xl border border-emerald-500/30 bg-emerald-500/10 px-4 py-3 text-xs text-emerald-700 dark:text-emerald-300">
          {banner}
        </div>
      )}

      <div className="rounded-xl border border-amber-500/30 bg-amber-500/10 px-4 py-2.5 text-xs text-amber-800 dark:text-amber-300">
        <strong>Advisory Policy:</strong> Statistical anomalies NEVER trigger automated paper revocation or student punishment.
        All findings require corroborated forensic evidence or investigator review.
      </div>

      {latest && (
        <>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <CorbelMetricCard
              label="Submissions Analyzed"
              value={latest.submission_count}
              footer={`${latest.centre_count} centres · ${latest.question_count} IRT items`}
            />
            <CorbelMetricCard
              label="Timing Coverage"
              value={`${latest.timing_coverage_pct}%`}
              footer={latest.summary.timing_telemetry_available ? 'Per-question dwell recorded' : 'No dwell timing data'}
            />
            <CorbelMetricCard
              label="Flagged Centres (Advisory)"
              value={latest.flagged_centres_count}
              footer={`Advisory incidents emitted: ${latest.advisory_incident_ids.length}`}
            />
            <CorbelMetricCard
              label="FDR Collusion Pairs"
              value={latest.flagged_pairs_count}
              footer={`Run status: ${latest.status.toUpperCase()}`}
            />
          </div>

          <section className="gp-card overflow-hidden">
            <div className="border-b border-border px-5 py-3 text-sm font-semibold text-foreground">
              Centre Difficulty-Controlled Risk Ranking ({latest.summary.centre_summaries?.length ?? 0} centres)
            </div>
            <Table className="text-xs">
              <TableHeader>
                <TableRow className="hover:bg-transparent">
                  <TableHead>Centre</TableHead>
                  <TableHead>Obs / Exp Acc</TableHead>
                  <TableHead>Person Fit (z)</TableHead>
                  <TableHead>Fast-Key Signal</TableHead>
                  <TableHead>Pairs</TableHead>
                  <TableHead>Risk</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {(latest.summary.centre_summaries ?? []).map((cs) => (
                  <TableRow key={cs.centre_id}>
                    <TableCell className="font-mono font-semibold text-foreground">{cs.centre_code}</TableCell>
                    <TableCell className="font-mono tabular-nums">
                      {(cs.observed_accuracy * 100).toFixed(1)}% / {(cs.paper_difficulty_expected_accuracy * 100).toFixed(1)}%
                    </TableCell>
                    <TableCell className="font-mono tabular-nums">{cs.mean_person_fit_z}</TableCell>
                    <TableCell className="font-mono tabular-nums">{cs.mean_fast_leak_signal}</TableCell>
                    <TableCell className="font-mono tabular-nums">{cs.significant_collusion_pairs}</TableCell>
                    <TableCell>
                      <StatusBadge
                        size="sm"
                        status={cs.flagged ? 'failed' : 'success'}
                        label={`${cs.risk_score.toFixed(2)} (${cs.severity})`}
                      />
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </section>

          <section className="gp-card overflow-hidden">
            <div className="border-b border-border px-5 py-3 text-sm font-semibold text-foreground">
              Advisory Statistical Findings ({latest.findings.length})
            </div>
            <Table className="text-xs">
              <TableHeader>
                <TableRow className="hover:bg-transparent">
                  <TableHead>Finding</TableHead>
                  <TableHead>Type</TableHead>
                  <TableHead>Z / FDR q</TableHead>
                  <TableHead>Status</TableHead>
                  <TableHead className="text-right">Human Review</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {latest.findings.length === 0 ? (
                  <TableRow>
                    <TableCell colSpan={5} className="px-4 py-6 text-center text-muted-foreground">
                      No statistical anomalies crossed advisory thresholds for this run.
                    </TableCell>
                  </TableRow>
                ) : (
                  latest.findings.map((f) => (
                    <TableRow key={f.id}>
                      <TableCell className="font-mono text-foreground">{f.finding_code}</TableCell>
                      <TableCell className="font-mono text-muted-foreground">{f.finding_type}</TableCell>
                      <TableCell className="font-mono tabular-nums">
                        z={f.z_score} · q={f.fdr_q_value}
                      </TableCell>
                      <TableCell>
                        <StatusBadge
                          size="sm"
                          status={
                            f.review_status === 'dismissed'
                              ? 'expired'
                              : f.review_status === 'confirmed_review'
                                ? 'in_review'
                                : 'pending'
                          }
                          label={f.review_status.toUpperCase()}
                        />
                      </TableCell>
                      <TableCell className="text-right space-x-1.5">
                        {f.review_status === 'advisory' && (
                          <>
                            <Button
                              size="sm"
                              variant="outline"
                              disabled={busy}
                              onClick={() => void handleReviewFinding(f.id, 'confirmed_review')}
                            >
                              <AlertTriangle className="h-3 w-3" />
                              Review
                            </Button>
                            <Button
                              size="sm"
                              variant="outline"
                              disabled={busy}
                              onClick={() => void handleReviewFinding(f.id, 'dismissed')}
                            >
                              <CheckCircle2 className="h-3 w-3" />
                              Dismiss FP
                            </Button>
                          </>
                        )}
                      </TableCell>
                    </TableRow>
                  ))
                )}
              </TableBody>
            </Table>
          </section>
        </>
      )}
    </div>
  );
}
