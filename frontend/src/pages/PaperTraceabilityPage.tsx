import { useCallback, useEffect, useState } from 'react';
import {
  FileCheck2,
  GitBranch,
  RefreshCw,
  Search,
  ShieldAlert,
  ShieldCheck,
  Upload,
} from 'lucide-react';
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
import type {
  ExamOverlapAnalysis,
  LeakMatchResult,
  PaperManifestCommitItem,
} from '../types/api';

interface TraceableExamOption {
  id: number;
  code: string;
  title: string;
  total_questions: number;
  max_allowed_overlap: number | null;
  active_job_id: number | null;
}

export function PaperTraceabilityPage() {
  const [exams, setExams] = useState<TraceableExamOption[]>([]);
  const [selectedExamId, setSelectedExamId] = useState<number | undefined>(undefined);
  const [overlapStats, setOverlapStats] = useState<ExamOverlapAnalysis | null>(null);
  const [manifests, setManifests] = useState<PaperManifestCommitItem[]>([]);
  const [leakText, setLeakText] = useState('');
  const [questionIdsInput, setQuestionIdsInput] = useState('');
  const [uploadFile, setUploadFile] = useState<File | null>(null);
  const [matchResult, setMatchResult] = useState<LeakMatchResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [banner, setBanner] = useState<string | null>(null);

  const loadExamData = useCallback(async (examId?: number) => {
    setBusy(true);
    setError(null);
    try {
      const exList = await api.listTraceableExams();
      setExams(exList);
      const targetId = examId ?? selectedExamId ?? exList[0]?.id;
      if (targetId && selectedExamId !== targetId) {
        setSelectedExamId(targetId);
      }
      if (!targetId) {
        setOverlapStats(null);
        setManifests([]);
        return;
      }
      const [stats, mans] = await Promise.all([
        api.getExamOverlapStats(targetId).catch(() => null),
        api.listExamManifests(targetId).catch(() => []),
      ]);
      setOverlapStats(stats);
      setManifests(mans);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load traceability data.');
    } finally {
      setBusy(false);
    }
  }, [selectedExamId]);

  useEffect(() => {
    void loadExamData();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const handleCommitManifests = async () => {
    if (!selectedExamId) return;
    setBusy(true);
    setError(null);
    setBanner(null);
    try {
      const commit = await api.commitExamManifests(selectedExamId);
      setBanner(
        `Committed pre-exam manifest root ${commit.commit_code} (${commit.leaf_count} papers, max pairwise overlap = ${commit.max_pairwise_overlap}).`
      );
      await loadExamData(selectedExamId);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to commit paper manifests.');
    } finally {
      setBusy(false);
    }
  };

  const handleRunLeakMatch = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedExamId) return;
    setBusy(true);
    setError(null);
    setBanner(null);
    try {
      if (uploadFile) {
        const res = await api.matchLeakUpload(selectedExamId, uploadFile, manifests[0]?.id);
        setMatchResult(res);
      } else {
        const texts = leakText
          .split(/\r?\n+/)
          .map((s) => s.trim())
          .filter(Boolean);
        const qids = questionIdsInput
          .split(/[\s,]+/)
          .map((s) => Number(s.trim()))
          .filter((n) => Number.isInteger(n) && n > 0);
        const res = await api.matchLeakText(selectedExamId, {
          texts,
          question_ids: qids,
          commit_id: manifests[0]?.id,
        });
        setMatchResult(res);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Leak matching failed.');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-6">
      <CorbelPageHeader
        eyebrow="Stage 2 · Provable Paper Traceability"
        title="Pairwise Overlap Audit & Leak Attribution"
        description="Empirically measures paper pair overlap from PostgreSQL manifests, anchors pre-exam Merkle manifest commitments externally, and traces leaked excerpts to candidate centres without overclaiming."
        actions={
          <div className="flex items-center gap-2">
            <select
              value={selectedExamId ?? ''}
              onChange={(e) => {
                const nextId = Number(e.target.value);
                setSelectedExamId(nextId);
                void loadExamData(nextId);
              }}
              className="rounded-lg border border-border bg-card px-3 py-1.5 text-xs text-foreground"
            >
              {exams.map((ex) => (
                <option key={ex.id} value={ex.id}>
                  {ex.code} — {ex.title}
                </option>
              ))}
            </select>
            <Button size="sm" variant="outline" disabled={busy} onClick={() => void loadExamData(selectedExamId)}>
              <RefreshCw className="h-3.5 w-3.5" />
              Refresh
            </Button>
            <Button size="sm" disabled={busy || !selectedExamId} onClick={() => void handleCommitManifests()}>
              <GitBranch className="h-3.5 w-3.5" />
              Commit Manifest Root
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

      {overlapStats && (
        <>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <CorbelMetricCard
              label="Empirical Max Overlap"
              value={`${overlapStats.max_overlap} / ${overlapStats.questions_per_paper}`}
              footer={`Min ${overlapStats.min_overlap} · Mean ${overlapStats.mean_overlap} · Median ${overlapStats.median_overlap}`}
            />
            <CorbelMetricCard
              label="Unique Attribution Bound"
              value={`>= ${overlapStats.provable_uniqueness_k} Qs`}
              footer={`Pairs evaluated: ${overlapStats.total_pairs.toLocaleString()}`}
            />
            <CorbelMetricCard
              label="Unique Full Sets"
              value={overlapStats.all_full_papers_unique ? 'Verified (100%)' : 'Duplicates Detected'}
              footer={`${overlapStats.paper_count} papers across centres`}
            />
            <CorbelMetricCard
              label="Pre-Exam Manifest Anchor"
              value={overlapStats.has_pre_exam_manifest_commit ? 'Committed' : 'Uncommitted'}
              footer={overlapStats.latest_commit_code ?? 'Commit prior to exam start'}
            />
          </div>

          <section className="gp-card overflow-hidden">
            <div className="flex items-center justify-between border-b border-border px-5 py-3">
              <div className="flex items-center gap-2">
                <FileCheck2 className="h-4 w-4 text-primary" />
                <h2 className="text-sm font-semibold text-foreground">
                  Empirical Pairwise Overlap Distribution ({overlapStats.total_pairs.toLocaleString()} pairs)
                </h2>
              </div>
              <span className="font-mono text-[11px] text-muted-foreground">
                p95: {overlapStats.p95_overlap} · std: {overlapStats.std_overlap}
              </span>
            </div>
            <div className="grid grid-cols-1 gap-4 p-5 lg:grid-cols-2">
              <div className="space-y-1.5">
                {overlapStats.histogram.map((bin) => {
                  const pct = Math.max(2, (bin.pair_count / Math.max(1, overlapStats.total_pairs)) * 100);
                  return (
                    <div key={bin.shared_questions} className="flex items-center gap-3 text-xs">
                      <span className="w-20 font-mono text-muted-foreground">
                        {bin.shared_questions} shared
                      </span>
                      <div className="h-2.5 flex-1 overflow-hidden rounded-full bg-muted">
                        <div className="h-full rounded-full bg-primary/80" style={{ width: `${pct}%` }} />
                      </div>
                      <span className="w-20 text-right font-mono tabular-nums text-foreground">
                        {bin.pair_count.toLocaleString()}
                      </span>
                    </div>
                  );
                })}
              </div>
              <div className="rounded-lg border border-border overflow-hidden">
                <Table className="text-xs">
                  <TableHeader>
                    <TableRow className="hover:bg-transparent">
                      <TableHead>Top Overlapping Pair</TableHead>
                      <TableHead className="text-right">Shared Qs</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {overlapStats.top_pairs.slice(0, 6).map((pair, idx) => (
                      <TableRow key={idx}>
                        <TableCell className="font-mono text-[11px]">
                          {pair.centre_a_code} &harr; {pair.centre_b_code}
                        </TableCell>
                        <TableCell className="text-right font-mono tabular-nums">
                          {pair.shared_questions} ({pair.overlap_pct}%)
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </div>
            </div>
          </section>
        </>
      )}

      {/* Leak Matching Workbench */}
      <section className="gp-card p-5 space-y-4">
        <div className="flex items-center justify-between border-b border-border/70 pb-3">
          <div className="flex items-center gap-2">
            <Search className="h-4 w-4 text-primary" />
            <h2 className="text-sm font-semibold text-foreground">
              Leaked Paper Matcher (Text Excerpts, Question IDs, or File Upload)
            </h2>
          </div>
          {manifests[0] && (
            <span className="font-mono text-[11px] text-muted-foreground">
              Anchoring against {manifests[0].commit_code}
            </span>
          )}
        </div>

        <form onSubmit={handleRunLeakMatch} className="grid grid-cols-1 gap-4 lg:grid-cols-2">
          <div className="space-y-2">
            <label className="text-xs font-medium text-foreground">
              Paste leaked question stems (one excerpt per line)
            </label>
            <textarea
              rows={5}
              value={leakText}
              onChange={(e) => setLeakText(e.target.value)}
              placeholder="Paste leaked question text lines or question codes here..."
              className="w-full rounded-lg border border-border bg-background p-3 font-mono text-xs text-foreground"
            />
          </div>
          <div className="space-y-3">
            <div>
              <label className="text-xs font-medium text-foreground">
                Or comma-separated leaked Question IDs
              </label>
              <input
                type="text"
                value={questionIdsInput}
                onChange={(e) => setQuestionIdsInput(e.target.value)}
                placeholder="e.g. 12, 48, 99, 140, 212"
                className="mt-1 w-full rounded-lg border border-border bg-background px-3 py-2 font-mono text-xs text-foreground"
              />
            </div>
            <div>
              <label className="text-xs font-medium text-foreground">
                Or upload text / screenshot file (optional OCR fallback)
              </label>
              <div className="mt-1 flex items-center gap-2">
                <input
                  type="file"
                  accept=".txt,.csv,.md,.json,.png,.jpg,.jpeg"
                  onChange={(e) => setUploadFile(e.target.files?.[0] ?? null)}
                  className="text-xs text-muted-foreground"
                />
                {uploadFile && (
                  <Button type="button" size="sm" variant="outline" onClick={() => setUploadFile(null)}>
                    Clear
                  </Button>
                )}
              </div>
            </div>
            <Button type="submit" disabled={busy || !selectedExamId}>
              <Upload className="h-3.5 w-3.5" />
              Trace Candidate Centres
            </Button>
          </div>
        </form>

        {matchResult && (
          <div className="space-y-3 border-t border-border pt-4">
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-border bg-muted/50 px-4 py-3 text-xs">
              <div className="space-y-1">
                <div className="flex items-center gap-2 font-semibold text-foreground">
                  {matchResult.attribution_status === 'unique_match' ? (
                    <ShieldCheck className="h-4 w-4 text-emerald-600" />
                  ) : (
                    <ShieldAlert className="h-4 w-4 text-amber-600" />
                  )}
                  <span>Report {matchResult.report_code}</span>
                  <StatusBadge
                    size="sm"
                    status={
                      matchResult.attribution_status === 'unique_match'
                        ? 'success'
                        : matchResult.attribution_status === 'ambiguous_multiple'
                          ? 'in_review'
                          : 'failed'
                    }
                    label={matchResult.attribution_status.toUpperCase()}
                  />
                </div>
                <p className="text-muted-foreground">{matchResult.explanation}</p>
              </div>
              <div className="font-mono text-[11px] text-muted-foreground">
                Matched Qs: {matchResult.matched_question_ids.length} · Merkle Verified:{' '}
                {matchResult.merkle_proof_verified ? 'YES' : 'NO'}
              </div>
            </div>

            <Table className="text-xs">
              <TableHeader>
                <TableRow className="hover:bg-transparent">
                  <TableHead>Candidate Centre</TableHead>
                  <TableHead>Paper</TableHead>
                  <TableHead>Matched / Contradictions</TableHead>
                  <TableHead>Subset Status</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {matchResult.ranked_candidates.map((cand) => (
                  <TableRow key={cand.centre_id}>
                    <TableCell className="font-mono font-semibold text-foreground">
                      {cand.centre_code}
                    </TableCell>
                    <TableCell className="font-mono text-muted-foreground">
                      {cand.paper_code} v{cand.paper_version}
                    </TableCell>
                    <TableCell className="font-mono tabular-nums">
                      <span className="text-emerald-700 dark:text-emerald-300">
                        +{cand.matching_count}
                      </span>{' '}
                      /{' '}
                      <span className="text-destructive">-{cand.contradiction_count}</span>
                    </TableCell>
                    <TableCell>
                      <StatusBadge
                        size="sm"
                        status={cand.consistent_subset ? 'success' : 'pending'}
                        label={cand.consistent_subset ? 'Consistent Subset' : 'Partial Conflict'}
                      />
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
        )}
      </section>
    </div>
  );
}
