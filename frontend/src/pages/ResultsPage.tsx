import { useCallback, useEffect, useState } from 'react';
import {
  AlertTriangle,
  ArrowDown,
  ArrowUp,
  ArrowUpDown,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  ClipboardCheck,
  FileBarChart2,
  History,
  RefreshCw,
  Search,
  Send,
  ShieldCheck,
} from 'lucide-react';
import { api } from '../api/client';
import { ConfirmActionDialog } from '../components/ConfirmActionDialog';
import { Button } from '@/components/ui/button';
import { CorbelPageHeader, CorbelSegmentedControl } from '@/components/ui/corbel-kit';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog';
import { StatusBadge, type StatusVariant } from '@/components/ui/status-badge';
import {
  Table,
  TableBody,
  TableCell,
  TableFooter,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table';
import type {
  AdminStudentReportDetail,
  AdminStudentResultRow,
  ResultEvaluationStatus,
  ResultPublicationStatus,
  ResultReviewPolicy,
  ResultsExamSummary,
  ResultsOverviewData,
} from '../types/api';

function evaluationBadgeProps(status: ResultEvaluationStatus): {
  variant: StatusVariant;
  label: string;
} {
  switch (status) {
    case 'evaluated':
      return { variant: 'success', label: 'Evaluated' };
    case 're_evaluated':
      return { variant: 'in_review', label: 'Re-evaluated' };
    case 'pending':
      return { variant: 'pending', label: 'Pending Evaluation' };
    default:
      return { variant: 'expired', label: 'Not Submitted' };
  }
}

function publicationBadgeProps(status: ResultPublicationStatus): {
  variant: StatusVariant;
  label: string;
} {
  return status === 'published'
    ? { variant: 'success', label: 'Published' }
    : { variant: 'pending', label: 'Unpublished' };
}

function questionStatusBadgeProps(status: 'correct' | 'incorrect' | 'unanswered'): {
  variant: StatusVariant;
  label: string;
} {
  switch (status) {
    case 'correct':
      return { variant: 'success', label: 'Correct' };
    case 'incorrect':
      return { variant: 'failed', label: 'Incorrect' };
    default:
      return { variant: 'expired', label: 'Unanswered' };
  }
}

function formatDateTime(iso: string | null | undefined): string {
  if (!iso) return '—';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString(undefined, {
    month: 'short',
    day: 'numeric',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  });
}

export function ResultsPage() {
  const [exams, setExams] = useState<ResultsExamSummary[]>([]);
  const [selectedExamId, setSelectedExamId] = useState<number | undefined>(undefined);
  const [overview, setOverview] = useState<ResultsOverviewData | null>(null);
  const [rows, setRows] = useState<AdminStudentResultRow[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [totalPages, setTotalPages] = useState(1);

  const [search, setSearch] = useState('');
  const [evalFilter, setEvalFilter] = useState('all');
  const [pubFilter, setPubFilter] = useState('all');
  const [sortBy, setSortBy] = useState('submitted_at');
  const [sortDir, setSortDir] = useState<'asc' | 'desc'>('desc');

  const [loadingOverview, setLoadingOverview] = useState(true);
  const [loadingTable, setLoadingTable] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [bannerMsg, setBannerMsg] = useState<{ tone: 'success' | 'error'; text: string } | null>(
    null,
  );

  // Publication & evaluation workflow controls
  const [evaluating, setEvaluating] = useState(false);
  const [publishing, setPublishing] = useState(false);
  const [publishPolicy, setPublishPolicy] = useState<ResultReviewPolicy>('full_review');
  const [confirmPublishOpen, setConfirmPublishOpen] = useState(false);

  // Post-publication correction dialog
  const [correctionOpen, setCorrectionOpen] = useState(false);
  const [correctionReason, setCorrectionReason] = useState('');
  const [correctionPolicy, setCorrectionPolicy] = useState<ResultReviewPolicy>('full_review');
  const [correctionAssignmentId, setCorrectionAssignmentId] = useState<number | undefined>(
    undefined,
  );
  const [submittingCorrection, setSubmittingCorrection] = useState(false);

  // Individual Student Report modal
  const [reportOpen, setReportOpen] = useState(false);
  const [reportLoading, setReportLoading] = useState(false);
  const [reportError, setReportError] = useState<string | null>(null);
  const [selectedReport, setSelectedReport] = useState<AdminStudentReportDetail | null>(null);
  const [questionFilter, setQuestionFilter] = useState<'all' | 'correct' | 'incorrect' | 'unanswered'>(
    'all',
  );

  const loadOverview = useCallback(async (examId?: number) => {
    setLoadingOverview(true);
    setError(null);
    try {
      const res = await api.getResultsOverview(examId);
      setExams(res.exams);
      setOverview(res.overview);
      if (res.overview) {
        setSelectedExamId(res.overview.exam_id);
        setPublishPolicy(res.overview.review_policy);
        setCorrectionPolicy(res.overview.review_policy);
      }
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setLoadingOverview(false);
    }
  }, []);

  const loadStudents = useCallback(async () => {
    if (!selectedExamId) {
      setRows([]);
      setTotal(0);
      setLoadingTable(false);
      return;
    }
    setLoadingTable(true);
    try {
      const res = await api.listResultStudents({
        exam_id: selectedExamId,
        search: search.trim() || undefined,
        evaluation_status: evalFilter,
        publication_status: pubFilter,
        sort_by: sortBy,
        sort_dir: sortDir,
        page,
        page_size: 25,
      });
      setRows(res.items);
      setTotal(res.total);
      setTotalPages(res.total_pages);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setLoadingTable(false);
    }
  }, [selectedExamId, search, evalFilter, pubFilter, sortBy, sortDir, page]);

  useEffect(() => {
    void loadOverview(selectedExamId);
  }, [loadOverview, selectedExamId]);

  useEffect(() => {
    void loadStudents();
  }, [loadStudents]);

  const refreshAll = async (examIdOverride?: number) => {
    await loadOverview(examIdOverride ?? selectedExamId);
    await loadStudents();
  };

  const handleSort = (column: string) => {
    if (sortBy === column) {
      setSortDir((prev) => (prev === 'asc' ? 'desc' : 'asc'));
    } else {
      setSortBy(column);
      setSortDir(column === 'student_name' || column === 'candidate_code' ? 'asc' : 'desc');
    }
    setPage(1);
  };

  const handleEvaluatePending = async () => {
    if (!selectedExamId) return;
    setEvaluating(true);
    setBannerMsg(null);
    try {
      const res = await api.evaluateExamResults({ exam_id: selectedExamId, re_evaluate: false });
      setBannerMsg({
        tone: 'success',
        text: `Evaluated ${res.evaluated_now} candidate submission(s) (${res.skipped_existing} already evaluated). Results remain unpublished until you explicitly publish them.`,
      });
      await refreshAll(selectedExamId);
    } catch (e) {
      setBannerMsg({ tone: 'error', text: (e as Error).message });
    } finally {
      setEvaluating(false);
    }
  };

  const handleConfirmPublish = async () => {
    if (!selectedExamId) return;
    setPublishing(true);
    setBannerMsg(null);
    try {
      const res = await api.publishExamResults({
        exam_id: selectedExamId,
        review_policy: publishPolicy,
      });
      setBannerMsg({
        tone: 'success',
        text: `Published evaluated results for ${res.exam_code} (${res.evaluated_count} candidate records, policy: ${
          res.review_policy === 'full_review' ? 'Full Question Review' : 'Scores & Topic Summary Only'
        }) by ${res.published_by_username}.`,
      });
      await refreshAll(selectedExamId);
    } catch (e) {
      setBannerMsg({ tone: 'error', text: (e as Error).message });
    } finally {
      setPublishing(false);
    }
  };

  const openCorrectionModal = (assignmentId?: number) => {
    setCorrectionAssignmentId(assignmentId);
    setCorrectionReason('');
    setCorrectionPolicy(overview?.review_policy ?? 'full_review');
    setCorrectionOpen(true);
  };

  const handleSubmitCorrection = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedExamId) return;
    setSubmittingCorrection(true);
    setBannerMsg(null);
    try {
      const res = await api.correctPublishedResults({
        exam_id: selectedExamId,
        reason: correctionReason.trim(),
        review_policy: correctionPolicy,
        assignment_id: correctionAssignmentId,
      });
      setCorrectionOpen(false);
      setBannerMsg({
        tone: 'success',
        text: `Audited correction recorded by ${res.corrected_by_username}: ${res.re_evaluated_count} submission(s) re-evaluated.`,
      });
      await refreshAll(selectedExamId);
      if (selectedReport && (!correctionAssignmentId || selectedReport.assignment_id === correctionAssignmentId)) {
        await openStudentReport(selectedReport.assignment_id);
      }
    } catch (err) {
      setBannerMsg({ tone: 'error', text: (err as Error).message });
    } finally {
      setSubmittingCorrection(false);
    }
  };

  const openStudentReport = async (assignmentId: number) => {
    setReportOpen(true);
    setReportLoading(true);
    setReportError(null);
    setQuestionFilter('all');
    try {
      const detail = await api.getStudentResultReport(assignmentId);
      setSelectedReport(detail);
    } catch (e) {
      setReportError((e as Error).message);
      setSelectedReport(null);
    } finally {
      setReportLoading(false);
    }
  };

  const renderSortIcon = (col: string) => {
    if (sortBy !== col) return <ArrowUpDown className="h-3.5 w-3.5 text-muted-foreground/60" />;
    return sortDir === 'asc' ? (
      <ArrowUp className="h-3.5 w-3.5 text-foreground" />
    ) : (
      <ArrowDown className="h-3.5 w-3.5 text-foreground" />
    );
  };

  const isPublished = overview?.publication_status === 'published';

  const filteredQuestions =
    selectedReport?.question_breakdown.filter((q) =>
      questionFilter === 'all' ? true : q.status === questionFilter,
    ) ?? [];

  return (
    <div className="space-y-6">
      <CorbelPageHeader
        eyebrow="Assessment Analytics & Custody Release"
        title="Examination Results & Performance Reports"
        description="Evaluate finalized candidate submissions against authoritative paper answer keys, inspect detailed performance breakdowns, and control result publication."
        badge={
          overview ? (
            <StatusBadge
              status={publicationBadgeProps(overview.publication_status).variant}
              label={publicationBadgeProps(overview.publication_status).label}
            />
          ) : undefined
        }
        actions={
          <div className="flex flex-wrap items-center gap-2">
            {exams.length > 0 && (
              <select
                aria-label="Select Examination"
                value={selectedExamId ?? ''}
                onChange={(e) => {
                  const id = Number(e.target.value);
                  setSelectedExamId(id);
                  setPage(1);
                }}
                className="h-9 rounded-lg border border-border bg-card px-3 text-xs font-medium text-foreground focus:outline-none focus:ring-2 focus:ring-ring"
              >
                {exams.map((ex) => (
                  <option key={ex.id} value={ex.id}>
                    {ex.code} — {ex.title}
                  </option>
                ))}
              </select>
            )}
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => void refreshAll()}
              disabled={loadingOverview || loadingTable}
            >
              <RefreshCw
                className={`h-3.5 w-3.5 ${loadingOverview || loadingTable ? 'animate-spin' : ''}`}
              />
              Refresh
            </Button>
          </div>
        }
      />

      {error && (
        <div className="rounded-xl border border-destructive/30 bg-destructive/5 px-4 py-3 text-sm text-destructive">
          {error}
        </div>
      )}

      {bannerMsg && (
        <div
          className={`flex items-start gap-2.5 rounded-xl border px-4 py-3 text-sm ${
            bannerMsg.tone === 'success'
              ? 'border-emerald-500/30 bg-emerald-500/5 text-emerald-700 dark:text-emerald-300'
              : 'border-destructive/30 bg-destructive/5 text-destructive'
          }`}
        >
          {bannerMsg.tone === 'success' ? (
            <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0" />
          ) : (
            <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
          )}
          <span>{bannerMsg.text}</span>
        </div>
      )}

      {loadingOverview && !overview ? (
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {[0, 1, 2, 3].map((i) => (
            <div key={i} className="h-28 animate-pulse rounded-xl border border-border bg-card" />
          ))}
        </div>
      ) : !overview ? (
        <div className="gp-card p-10 text-center">
          <FileBarChart2 className="mx-auto h-8 w-8 text-muted-foreground" />
          <h2 className="mt-3 text-sm font-semibold text-foreground">No Examinations Configured</h2>
          <p className="mt-1 text-xs text-muted-foreground">
            Create an examination and assign student sessions before evaluating results.
          </p>
        </div>
      ) : (
        <>
          {/* Results Overview Metrics */}
          <section aria-label="Results Overview" className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-5">
            <div className="gp-card p-4">
              <p className="text-[11px] font-medium uppercase tracking-wider text-muted-foreground">
                Registered Candidates
              </p>
              <p className="mt-2 font-mono text-2xl font-semibold tabular-nums text-foreground">
                {overview.registered_students}
              </p>
              <p className="mt-1 text-xs text-muted-foreground">
                {overview.not_submitted_count} not yet submitted
              </p>
            </div>

            <div className="gp-card p-4">
              <p className="text-[11px] font-medium uppercase tracking-wider text-muted-foreground">
                Submitted Attempts
              </p>
              <p className="mt-2 font-mono text-2xl font-semibold tabular-nums text-foreground">
                {overview.submitted_count}
              </p>
              <p className="mt-1 text-xs text-muted-foreground">
                {overview.evaluated_count} evaluated · {overview.pending_evaluation_count} pending
              </p>
            </div>

            <div className="gp-card p-4">
              <p className="text-[11px] font-medium uppercase tracking-wider text-muted-foreground">
                Average Score
              </p>
              <p className="mt-2 font-mono text-2xl font-semibold tabular-nums text-foreground">
                {overview.average_marks !== null
                  ? `${overview.average_marks} / ${overview.maximum_marks}`
                  : '—'}
              </p>
              <p className="mt-1 text-xs text-muted-foreground">
                {overview.average_percentage !== null
                  ? `${overview.average_percentage}% mean accuracy`
                  : 'No evaluated submissions yet'}
              </p>
            </div>

            <div className="gp-card p-4">
              <p className="text-[11px] font-medium uppercase tracking-wider text-muted-foreground">
                Score Range
              </p>
              <p className="mt-2 font-mono text-2xl font-semibold tabular-nums text-foreground">
                {overview.highest_marks !== null && overview.lowest_marks !== null
                  ? `${overview.lowest_marks} – ${overview.highest_marks}`
                  : '—'}
              </p>
              <p className="mt-1 text-xs text-muted-foreground">
                {overview.highest_marks !== null
                  ? `Lowest to highest (${overview.total_questions} Qs)`
                  : 'Pending first evaluation'}
              </p>
            </div>

            <div className="gp-card p-4">
              <p className="text-[11px] font-medium uppercase tracking-wider text-muted-foreground">
                Pass / Fail Threshold
              </p>
              <p className="mt-2 text-sm font-semibold text-foreground">
                {overview.grading_configured
                  ? `${overview.pass_count ?? 0} Pass / ${overview.fail_count ?? 0} Fail`
                  : 'Not Configured'}
              </p>
              <p className="mt-1 text-xs text-muted-foreground">
                Blueprint defines {overview.maximum_marks} max marks without a pass cut-off.
              </p>
            </div>
          </section>

          {/* Controlled Publication & Evaluation Workflow Panel */}
          <section className="gp-card p-5">
            <div className="flex flex-col gap-4 lg:flex-row lg:items-center lg:justify-between">
              <div className="space-y-1">
                <div className="flex flex-wrap items-center gap-2.5">
                  <h2 className="text-sm font-semibold text-foreground">
                    Evaluation & Publication Control
                  </h2>
                  <StatusBadge
                    status={publicationBadgeProps(overview.publication_status).variant}
                    label={publicationBadgeProps(overview.publication_status).label}
                  />
                  {isPublished && (
                    <span className="rounded-md bg-muted px-2 py-0.5 font-mono text-[11px] text-muted-foreground">
                      Policy:{' '}
                      {overview.review_policy === 'full_review'
                        ? 'Full Question Review'
                        : 'Scores Only'}
                    </span>
                  )}
                </div>
                <p className="text-xs text-muted-foreground">
                  {isPublished ? (
                    <>
                      Published by{' '}
                      <span className="font-medium text-foreground">
                        {overview.published_by_username ?? 'Super Admin'}
                      </span>{' '}
                      on {formatDateTime(overview.published_at)}.
                      {overview.last_correction_at && (
                        <>
                          {' '}
                          Last audited correction: {formatDateTime(overview.last_correction_at)} (
                          {overview.last_correction_reason}).
                        </>
                      )}
                    </>
                  ) : (
                    'Evaluated results remain hidden from candidates until you verify them and confirm official publication.'
                  )}
                </p>
              </div>

              <div className="flex flex-wrap items-center gap-2.5">
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  disabled={evaluating || overview.submitted_count === 0}
                  onClick={() => void handleEvaluatePending()}
                >
                  <ClipboardCheck className="h-3.5 w-3.5" />
                  {evaluating
                    ? 'Evaluating…'
                    : overview.pending_evaluation_count > 0
                      ? `Evaluate Pending (${overview.pending_evaluation_count})`
                      : 'Evaluate Finalized Submissions'}
                </Button>

                {!isPublished ? (
                  <>
                    <select
                      aria-label="Student Review Policy"
                      value={publishPolicy}
                      onChange={(e) => setPublishPolicy(e.target.value as ResultReviewPolicy)}
                      className="h-8 rounded-md border border-border bg-card px-2.5 text-xs text-foreground focus:outline-none focus:ring-2 focus:ring-ring"
                    >
                      <option value="full_review">Policy: Full Question & Key Review</option>
                      <option value="scores_only">Policy: Scores & Topic Summary Only</option>
                    </select>
                    <Button
                      type="button"
                      size="sm"
                      disabled={publishing || overview.evaluated_count === 0}
                      onClick={() => setConfirmPublishOpen(true)}
                    >
                      <Send className="h-3.5 w-3.5" />
                      {publishing ? 'Publishing…' : 'Publish Results'}
                    </Button>
                  </>
                ) : (
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    onClick={() => openCorrectionModal(undefined)}
                  >
                    <History className="h-3.5 w-3.5" />
                    Audited Post-Publication Correction
                  </Button>
                )}
              </div>
            </div>
          </section>

          {/* Student Results Table */}
          <section className="gp-card overflow-hidden">
            <div className="flex flex-col gap-3 border-b border-border p-4 sm:flex-row sm:items-center sm:justify-between">
              <div className="relative flex-1 max-w-sm">
                <Search className="pointer-events-none absolute left-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-muted-foreground" />
                <input
                  type="text"
                  value={search}
                  onChange={(e) => {
                    setSearch(e.target.value);
                    setPage(1);
                  }}
                  placeholder="Search name, candidate code, roll, paper…"
                  className="h-9 w-full rounded-lg border border-border bg-background pl-8 pr-3 text-xs text-foreground placeholder:text-muted-foreground focus:outline-none focus:ring-2 focus:ring-ring"
                />
              </div>

              <div className="flex flex-wrap items-center gap-2">
                <select
                  aria-label="Filter by evaluation status"
                  value={evalFilter}
                  onChange={(e) => {
                    setEvalFilter(e.target.value);
                    setPage(1);
                  }}
                  className="h-9 rounded-lg border border-border bg-background px-2.5 text-xs text-foreground focus:outline-none focus:ring-2 focus:ring-ring"
                >
                  <option value="all">All Evaluation States</option>
                  <option value="evaluated">Evaluated / Re-evaluated</option>
                  <option value="pending">Pending Evaluation</option>
                  <option value="not_submitted">Not Submitted</option>
                </select>

                <select
                  aria-label="Filter by publication status"
                  value={pubFilter}
                  onChange={(e) => {
                    setPubFilter(e.target.value);
                    setPage(1);
                  }}
                  className="h-9 rounded-lg border border-border bg-background px-2.5 text-xs text-foreground focus:outline-none focus:ring-2 focus:ring-ring"
                >
                  <option value="all">All Publication States</option>
                  <option value="unpublished">Unpublished</option>
                  <option value="published">Published</option>
                </select>
              </div>
            </div>

            {loadingTable ? (
              <div className="space-y-2 p-6">
                {[0, 1, 2, 3, 4].map((i) => (
                  <div key={i} className="h-10 animate-pulse rounded bg-muted/60" />
                ))}
              </div>
            ) : rows.length === 0 ? (
              <div className="p-10 text-center">
                <p className="text-sm font-medium text-foreground">No matching candidate records</p>
                <p className="mt-1 text-xs text-muted-foreground">
                  Adjust your search or status filters, or assign candidates to an exam session.
                </p>
              </div>
            ) : (
              <Table>
                <TableHeader>
                  <TableRow className="hover:bg-transparent">
                    <TableHead>
                      <button
                        type="button"
                        onClick={() => handleSort('student_name')}
                        className="inline-flex items-center gap-1 font-medium hover:text-foreground cursor-pointer"
                      >
                        Student
                        {renderSortIcon('student_name')}
                      </button>
                    </TableHead>
                    <TableHead>
                      <button
                        type="button"
                        onClick={() => handleSort('candidate_code')}
                        className="inline-flex items-center gap-1 font-medium hover:text-foreground cursor-pointer"
                      >
                        Candidate ID
                        {renderSortIcon('candidate_code')}
                      </button>
                    </TableHead>
                    <TableHead>Exam & Paper</TableHead>
                    <TableHead>
                      <button
                        type="button"
                        onClick={() => handleSort('marks_obtained')}
                        className="inline-flex items-center gap-1 font-medium hover:text-foreground cursor-pointer"
                      >
                        Marks
                        {renderSortIcon('marks_obtained')}
                      </button>
                    </TableHead>
                    <TableHead>
                      <button
                        type="button"
                        onClick={() => handleSort('percentage')}
                        className="inline-flex items-center gap-1 font-medium hover:text-foreground cursor-pointer"
                      >
                        Percentage
                        {renderSortIcon('percentage')}
                      </button>
                    </TableHead>
                    <TableHead>
                      <button
                        type="button"
                        onClick={() => handleSort('evaluation_status')}
                        className="inline-flex items-center gap-1 font-medium hover:text-foreground cursor-pointer"
                      >
                        Evaluation
                        {renderSortIcon('evaluation_status')}
                      </button>
                    </TableHead>
                    <TableHead>Publication</TableHead>
                    <TableHead className="text-right">Report</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {rows.map((row) => {
                    const evalBadge = evaluationBadgeProps(row.evaluation_status);
                    const pubBadge = publicationBadgeProps(row.publication_status);
                    return (
                      <TableRow
                        key={row.assignment_id}
                        className="cursor-pointer"
                        onClick={() => void openStudentReport(row.assignment_id)}
                      >
                        <TableCell>
                          <div className="font-medium text-foreground">{row.student_name}</div>
                          <div className="text-[11px] text-muted-foreground">
                            Roll {row.roll_number} · {row.centre_code}
                          </div>
                        </TableCell>
                        <TableCell className="font-mono text-xs text-muted-foreground">
                          {row.candidate_code}
                        </TableCell>
                        <TableCell>
                          <div className="font-mono text-xs text-foreground">{row.exam_code}</div>
                          <div className="font-mono text-[11px] text-muted-foreground">
                            {row.paper_code ?? 'Unresolved Paper'}
                          </div>
                        </TableCell>
                        <TableCell className="font-mono text-xs tabular-nums">
                          {row.marks_obtained !== null ? (
                            <span className="font-semibold text-foreground">
                              {row.marks_obtained}{' '}
                              <span className="font-normal text-muted-foreground">
                                / {row.maximum_marks}
                              </span>
                            </span>
                          ) : (
                            <span className="text-muted-foreground">—</span>
                          )}
                        </TableCell>
                        <TableCell className="font-mono text-xs tabular-nums">
                          {row.percentage !== null ? `${row.percentage}%` : '—'}
                        </TableCell>
                        <TableCell>
                          <StatusBadge status={evalBadge.variant} label={evalBadge.label} size="sm" />
                        </TableCell>
                        <TableCell>
                          <StatusBadge status={pubBadge.variant} label={pubBadge.label} size="sm" />
                        </TableCell>
                        <TableCell className="text-right">
                          <Button
                            type="button"
                            variant="outline"
                            size="sm"
                            onClick={(e) => {
                              e.stopPropagation();
                              void openStudentReport(row.assignment_id);
                            }}
                          >
                            View Report
                          </Button>
                        </TableCell>
                      </TableRow>
                    );
                  })}
                </TableBody>
                <TableFooter>
                  <TableRow>
                    <TableCell colSpan={8} className="bg-card">
                      <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-muted-foreground">
                        <span>
                          Showing page <span className="font-mono text-foreground">{page}</span> of{' '}
                          <span className="font-mono text-foreground">{totalPages}</span> ({total}{' '}
                          candidate records)
                        </span>
                        <div className="flex items-center gap-1.5">
                          <Button
                            type="button"
                            variant="outline"
                            size="sm"
                            disabled={page <= 1}
                            onClick={() => setPage((p) => Math.max(1, p - 1))}
                          >
                            <ChevronLeft className="h-3.5 w-3.5" />
                            Prev
                          </Button>
                          <Button
                            type="button"
                            variant="outline"
                            size="sm"
                            disabled={page >= totalPages}
                            onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
                          >
                            Next
                            <ChevronRight className="h-3.5 w-3.5" />
                          </Button>
                        </div>
                      </div>
                    </TableCell>
                  </TableRow>
                </TableFooter>
              </Table>
            )}
          </section>
        </>
      )}

      {/* Global AlertDialog Confirmation for Official Publication */}
      <ConfirmActionDialog
        open={confirmPublishOpen}
        onOpenChange={setConfirmPublishOpen}
        title="Publish Examination Results?"
        description={
          <div className="space-y-2 text-xs leading-relaxed">
            <p>
              You are about to publish evaluated results for{' '}
              <span className="font-semibold text-foreground">{overview?.exam_code}</span> (
              <span className="font-semibold text-foreground">
                {overview?.evaluated_count ?? 0}
              </span>{' '}
              evaluated candidate record(s)).
            </p>
            <p>
              Candidate Review Policy:{' '}
              <span className="font-medium text-foreground">
                {publishPolicy === 'full_review'
                  ? 'Full Question Breakdown & Correct Answer Key'
                  : 'Scores & Topic Summary Only (Answer Key Hidden)'}
              </span>
              .
            </p>
            <p className="text-muted-foreground">
              Once published, candidates will be able to view their own official results, and duplicate
              publication is blocked. Post-publication changes require an audited correction entry.
            </p>
          </div>
        }
        confirmLabel="Confirm Publication"
        busy={publishing}
        onConfirm={handleConfirmPublish}
      />

      {/* Audited Post-Publication Correction Dialog */}
      <Dialog open={correctionOpen} onOpenChange={setCorrectionOpen}>
        <DialogContent className="sm:max-w-lg">
          <DialogHeader>
            <DialogTitle>Audited Post-Publication Correction</DialogTitle>
            <DialogDescription>
              {correctionAssignmentId
                ? `Re-evaluate assignment #${correctionAssignmentId} and record an immutable audit trail entry.`
                : `Re-evaluate published submissions for ${overview?.exam_code ?? 'this exam'} and/or update the student review policy with an audit reason.`}
            </DialogDescription>
          </DialogHeader>
          <form onSubmit={handleSubmitCorrection} className="space-y-4">
            <div className="space-y-1.5">
              <label className="text-xs font-medium text-foreground" htmlFor="correction-policy">
                Result Review Policy
              </label>
              <select
                id="correction-policy"
                value={correctionPolicy}
                onChange={(e) => setCorrectionPolicy(e.target.value as ResultReviewPolicy)}
                className="h-9 w-full rounded-lg border border-border bg-background px-3 text-xs text-foreground focus:outline-none focus:ring-2 focus:ring-ring"
              >
                <option value="full_review">Full Question & Correct Key Review</option>
                <option value="scores_only">Scores & Topic Summary Only</option>
              </select>
            </div>

            <div className="space-y-1.5">
              <label className="text-xs font-medium text-foreground" htmlFor="correction-reason">
                Mandatory Audit Reason
              </label>
              <textarea
                id="correction-reason"
                required
                minLength={5}
                rows={3}
                value={correctionReason}
                onChange={(e) => setCorrectionReason(e.target.value)}
                placeholder="Explain why published results or review policy are being updated…"
                className="w-full rounded-lg border border-border bg-background p-3 text-xs text-foreground placeholder:text-muted-foreground focus:outline-none focus:ring-2 focus:ring-ring"
              />
            </div>

            <div className="flex justify-end gap-2">
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => setCorrectionOpen(false)}
              >
                Cancel
              </Button>
              <Button
                type="submit"
                size="sm"
                disabled={submittingCorrection || correctionReason.trim().length < 5}
              >
                {submittingCorrection ? 'Applying Correction…' : 'Record Audited Correction'}
              </Button>
            </div>
          </form>
        </DialogContent>
      </Dialog>

      {/* Individual Student Report Dialog (9 Sections) */}
      <Dialog open={reportOpen} onOpenChange={setReportOpen}>
        <DialogContent className="max-h-[90vh] overflow-y-auto sm:max-w-5xl">
          <DialogHeader>
            <DialogTitle>
              {selectedReport
                ? `Candidate Result Report — ${selectedReport.student.full_name}`
                : 'Candidate Result Report'}
            </DialogTitle>
            <DialogDescription>
              {selectedReport
                ? `${selectedReport.student.candidate_code} · Roll ${selectedReport.student.roll_number} · ${selectedReport.exam.code} (${selectedReport.exam.paper_code ?? 'Paper unassigned'})`
                : 'Authoritative backend evaluation breakdown'}
            </DialogDescription>
          </DialogHeader>

          {reportLoading ? (
            <div className="space-y-3 py-6">
              <div className="h-24 animate-pulse rounded-xl bg-muted" />
              <div className="h-48 animate-pulse rounded-xl bg-muted" />
            </div>
          ) : reportError ? (
            <div className="rounded-xl border border-destructive/30 bg-destructive/5 p-4 text-sm text-destructive">
              {reportError}
            </div>
          ) : selectedReport ? (
            <div className="space-y-6 pt-2">
              {/* 1. Student & Exam Details + 9. Evaluation/Submission Audit */}
              <div className="grid grid-cols-1 gap-4 rounded-xl border border-border bg-muted/30 p-4 md:grid-cols-2">
                <dl className="grid grid-cols-2 gap-x-4 gap-y-2 text-xs">
                  <div>
                    <dt className="text-muted-foreground">Candidate</dt>
                    <dd className="font-medium text-foreground">{selectedReport.student.full_name}</dd>
                  </div>
                  <div>
                    <dt className="text-muted-foreground">Candidate Code / Roll</dt>
                    <dd className="font-mono text-foreground">
                      {selectedReport.student.candidate_code} / {selectedReport.student.roll_number}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-muted-foreground">Centre / Seat</dt>
                    <dd className="text-foreground">
                      {selectedReport.student.centre_code} · Seat {selectedReport.student.seat_number}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-muted-foreground">Paper / Session</dt>
                    <dd className="font-mono text-foreground">
                      {selectedReport.exam.paper_code ?? '—'} · {selectedReport.exam.session_code}
                    </dd>
                  </div>
                </dl>

                <dl className="grid grid-cols-2 gap-x-4 gap-y-2 text-xs">
                  <div>
                    <dt className="text-muted-foreground">Submission</dt>
                    <dd className="text-foreground">
                      {selectedReport.submission_status} · {formatDateTime(selectedReport.submitted_at)}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-muted-foreground">Evaluated</dt>
                    <dd className="text-foreground">
                      {selectedReport.evaluated_at
                        ? `${formatDateTime(selectedReport.evaluated_at)} (${selectedReport.evaluated_by_username ?? 'admin'})`
                        : 'Pending'}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-muted-foreground">Status</dt>
                    <dd className="mt-0.5 flex flex-wrap gap-1.5">
                      <StatusBadge
                        status={evaluationBadgeProps(selectedReport.evaluation_status).variant}
                        label={evaluationBadgeProps(selectedReport.evaluation_status).label}
                        size="sm"
                      />
                      <StatusBadge
                        status={publicationBadgeProps(selectedReport.publication_status).variant}
                        label={publicationBadgeProps(selectedReport.publication_status).label}
                        size="sm"
                      />
                    </dd>
                  </div>
                  <div>
                    <dt className="text-muted-foreground">Published</dt>
                    <dd className="text-foreground">
                      {selectedReport.published_at
                        ? `${formatDateTime(selectedReport.published_at)} (${selectedReport.published_by_username ?? 'admin'})`
                        : 'Unpublished'}
                    </dd>
                  </div>
                </dl>
              </div>

              {selectedReport.correction_note && (
                <div className="rounded-lg border border-amber-500/30 bg-amber-500/5 px-3.5 py-2.5 text-xs text-foreground">
                  <span className="font-semibold">Correction Note:</span>{' '}
                  {selectedReport.correction_note} ({selectedReport.corrected_by_username} ·{' '}
                  {formatDateTime(selectedReport.corrected_at)})
                </div>
              )}

              {/* 2–6. Score & Answer Summary */}
              {selectedReport.marks_obtained !== null ? (
                <>
                  <div className="grid grid-cols-2 gap-3 sm:grid-cols-5">
                    <div className="rounded-xl border border-border bg-card p-3.5">
                      <p className="text-[11px] text-muted-foreground">Marks Obtained</p>
                      <p className="mt-1 font-mono text-lg font-semibold tabular-nums text-foreground">
                        {selectedReport.marks_obtained} / {selectedReport.maximum_marks}
                      </p>
                    </div>
                    <div className="rounded-xl border border-border bg-card p-3.5">
                      <p className="text-[11px] text-muted-foreground">Percentage</p>
                      <p className="mt-1 font-mono text-lg font-semibold tabular-nums text-foreground">
                        {selectedReport.percentage}%
                      </p>
                    </div>
                    <div className="rounded-xl border border-border bg-card p-3.5">
                      <p className="text-[11px] text-muted-foreground">Correct</p>
                      <p className="mt-1 font-mono text-lg font-semibold tabular-nums text-emerald-600 dark:text-emerald-400">
                        {selectedReport.correct_count}
                      </p>
                    </div>
                    <div className="rounded-xl border border-border bg-card p-3.5">
                      <p className="text-[11px] text-muted-foreground">Incorrect</p>
                      <p className="mt-1 font-mono text-lg font-semibold tabular-nums text-destructive">
                        {selectedReport.incorrect_count}
                      </p>
                    </div>
                    <div className="rounded-xl border border-border bg-card p-3.5">
                      <p className="text-[11px] text-muted-foreground">Unanswered</p>
                      <p className="mt-1 font-mono text-lg font-semibold tabular-nums text-muted-foreground">
                        {selectedReport.unanswered_count}
                      </p>
                    </div>
                  </div>

                  {/* 7. Topic-wise Performance */}
                  <div className="space-y-2.5">
                    <h3 className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
                      Topic-Wise Performance ({selectedReport.topic_breakdown.length} topics)
                    </h3>
                    <div className="overflow-hidden rounded-xl border border-border">
                      <Table>
                        <TableHeader>
                          <TableRow className="hover:bg-transparent">
                            <TableHead>Topic</TableHead>
                            <TableHead>Questions</TableHead>
                            <TableHead>Correct</TableHead>
                            <TableHead>Incorrect</TableHead>
                            <TableHead>Unanswered</TableHead>
                            <TableHead>Marks</TableHead>
                            <TableHead className="text-right">Accuracy</TableHead>
                          </TableRow>
                        </TableHeader>
                        <TableBody>
                          {selectedReport.topic_breakdown.map((t) => (
                            <TableRow key={t.topic_id}>
                              <TableCell>
                                <span className="font-mono text-xs text-muted-foreground mr-2">
                                  {t.topic_code}
                                </span>
                                <span className="text-xs font-medium text-foreground">
                                  {t.topic_name}
                                </span>
                              </TableCell>
                              <TableCell className="font-mono text-xs tabular-nums">
                                {t.total_questions}
                              </TableCell>
                              <TableCell className="font-mono text-xs tabular-nums text-emerald-600 dark:text-emerald-400">
                                {t.correct_count}
                              </TableCell>
                              <TableCell className="font-mono text-xs tabular-nums text-destructive">
                                {t.incorrect_count}
                              </TableCell>
                              <TableCell className="font-mono text-xs tabular-nums text-muted-foreground">
                                {t.unanswered_count}
                              </TableCell>
                              <TableCell className="font-mono text-xs tabular-nums">
                                {t.marks_obtained} / {t.maximum_marks}
                              </TableCell>
                              <TableCell className="text-right font-mono text-xs tabular-nums">
                                {t.percentage}%
                              </TableCell>
                            </TableRow>
                          ))}
                        </TableBody>
                      </Table>
                    </div>
                  </div>

                  {/* 8. Question-wise Response Breakdown */}
                  <div className="space-y-3">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <h3 className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
                        Question-Wise Response Breakdown
                      </h3>
                      <CorbelSegmentedControl
                        ariaLabel="Filter question breakdown"
                        size="sm"
                        value={questionFilter}
                        onChange={setQuestionFilter}
                        items={[
                          {
                            id: 'all',
                            label: 'All',
                            count: selectedReport.question_breakdown.length,
                          },
                          {
                            id: 'correct',
                            label: 'Correct',
                            count: selectedReport.correct_count ?? 0,
                          },
                          {
                            id: 'incorrect',
                            label: 'Incorrect',
                            count: selectedReport.incorrect_count ?? 0,
                          },
                          {
                            id: 'unanswered',
                            label: 'Unanswered',
                            count: selectedReport.unanswered_count ?? 0,
                          },
                        ]}
                      />
                    </div>

                    <div className="space-y-2.5">
                      {filteredQuestions.map((q) => {
                        const qBadge = questionStatusBadgeProps(q.status);
                        const optionList: Array<{ key: 'A' | 'B' | 'C' | 'D'; text: string }> = [
                          { key: 'A', text: q.option_a },
                          { key: 'B', text: q.option_b },
                          { key: 'C', text: q.option_c },
                          { key: 'D', text: q.option_d },
                        ];
                        return (
                          <div
                            key={`${q.position}-${q.question_id}`}
                            className="rounded-xl border border-border bg-card p-4"
                          >
                            <div className="flex flex-wrap items-center justify-between gap-2">
                              <div className="flex flex-wrap items-center gap-2 text-xs">
                                <span className="font-mono font-semibold text-foreground">
                                  Q{q.position}
                                </span>
                                <span className="font-mono text-muted-foreground">
                                  {q.question_code}
                                </span>
                                <span className="rounded bg-muted px-1.5 py-0.5 text-[11px] text-muted-foreground">
                                  {q.topic_name}
                                </span>
                                <span className="text-[11px] uppercase text-muted-foreground">
                                  {q.difficulty}
                                </span>
                              </div>
                              <div className="flex items-center gap-2">
                                <span className="font-mono text-xs tabular-nums text-foreground">
                                  {q.marks_awarded} / {q.marks_possible} mark
                                </span>
                                <StatusBadge
                                  status={qBadge.variant}
                                  label={qBadge.label}
                                  size="sm"
                                />
                              </div>
                            </div>

                            <p className="mt-2 text-sm leading-relaxed text-foreground">{q.stem}</p>

                            <div className="mt-3 grid grid-cols-1 gap-1.5 sm:grid-cols-2">
                              {optionList.map((opt) => {
                                const isSelected = q.selected_option === opt.key;
                                const isCorrect = q.correct_option === opt.key;
                                return (
                                  <div
                                    key={opt.key}
                                    className={`flex items-start justify-between gap-2 rounded-lg border px-3 py-2 text-xs ${
                                      isCorrect
                                        ? 'border-emerald-500/40 bg-emerald-500/10 text-foreground'
                                        : isSelected && !isCorrect
                                          ? 'border-destructive/40 bg-destructive/10 text-foreground'
                                          : 'border-border bg-background text-muted-foreground'
                                    }`}
                                  >
                                    <div>
                                      <span className="font-mono font-semibold mr-1.5">
                                        {opt.key}.
                                      </span>
                                      <span>{opt.text}</span>
                                    </div>
                                    <div className="flex shrink-0 items-center gap-1">
                                      {isSelected && (
                                        <span className="rounded bg-foreground/10 px-1.5 py-0.5 text-[10px] font-medium text-foreground">
                                          Selected
                                        </span>
                                      )}
                                      {isCorrect && (
                                        <span className="rounded bg-emerald-600/15 px-1.5 py-0.5 text-[10px] font-medium text-emerald-700 dark:text-emerald-300">
                                          Key
                                        </span>
                                      )}
                                    </div>
                                  </div>
                                );
                              })}
                            </div>
                          </div>
                        );
                      })}
                    </div>
                  </div>
                </>
              ) : (
                <div className="rounded-xl border border-border bg-muted/30 p-6 text-center">
                  <ShieldCheck className="mx-auto h-7 w-7 text-muted-foreground" />
                  <p className="mt-2 text-sm font-medium text-foreground">
                    Submission Not Yet Evaluated
                  </p>
                  <p className="mt-1 text-xs text-muted-foreground">
                    {selectedReport.evaluation_status === 'pending'
                      ? 'This candidate submitted responses. Run evaluation to generate marks and topic breakdowns.'
                      : 'This candidate has not finalized a submission yet.'}
                  </p>
                </div>
              )}

              {selectedReport.publication_status === 'published' && (
                <div className="flex justify-end border-t border-border pt-4">
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    onClick={() => openCorrectionModal(selectedReport.assignment_id)}
                  >
                    <History className="h-3.5 w-3.5" />
                    Re-evaluate This Candidate (Audited)
                  </Button>
                </div>
              )}
            </div>
          ) : null}
        </DialogContent>
      </Dialog>
    </div>
  );
}
