import { useCallback, useEffect, useState } from 'react';
import { VayronMark } from '../../components/VayronLogo';
import { Award, CheckCircle2, Clock, FileText, Lock, LogOut } from 'lucide-react';
import { Link } from 'react-router-dom';
import { studentApi } from '../../api/authClient';
import { Button } from '@/components/ui/button';
import { StatusBadge, type StatusVariant } from '@/components/ui/status-badge';
import { ThemeToggle } from '@/components/ui/theme-toggle';
import type { DatabaseHealthState } from '../../types/api';
import type {
  AuthenticatedUser,
  StudentOverview,
  StudentPublishedResultDetail,
  StudentPublishedResultItem,
} from '../../types/rbac';

function formatResultDate(iso: string | null | undefined): string {
  if (!iso) return '—';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleDateString(undefined, {
    month: 'short',
    day: 'numeric',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  });
}

function questionBadge(status: 'correct' | 'incorrect' | 'unanswered'): {
  variant: StatusVariant;
  label: string;
} {
  if (status === 'correct') return { variant: 'success', label: 'Correct' };
  if (status === 'incorrect') return { variant: 'failed', label: 'Incorrect' };
  return { variant: 'expired', label: 'Unanswered' };
}

export function StudentResultsView({
  user,
  dbState,
  overview,
  onLogout,
}: {
  user: AuthenticatedUser;
  dbState: DatabaseHealthState;
  overview: StudentOverview | null;
  onLogout: () => void;
}) {
  const [items, setItems] = useState<StudentPublishedResultItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [selectedDetail, setSelectedDetail] = useState<StudentPublishedResultDetail | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailError, setDetailError] = useState<string | null>(null);

  const loadResults = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await studentApi.listResults();
      setItems(res.items);
      const firstPublished = res.items.find((it) => it.is_published);
      if (firstPublished) {
        setDetailLoading(true);
        try {
          const detail = await studentApi.getResultDetail(firstPublished.assignment_id);
          setSelectedDetail(detail);
        } catch (de) {
          setDetailError((de as Error).message);
        } finally {
          setDetailLoading(false);
        }
      } else {
        setSelectedDetail(null);
      }
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadResults();
  }, [loadResults]);

  const handleSelectExamResult = async (assignmentId: number) => {
    setDetailLoading(true);
    setDetailError(null);
    try {
      const detail = await studentApi.getResultDetail(assignmentId);
      setSelectedDetail(detail);
    } catch (e) {
      setDetailError((e as Error).message);
    } finally {
      setDetailLoading(false);
    }
  };

  return (
    <div className="flex min-h-screen flex-col">
      <header className="border-b border-border bg-card">
        <div className="mx-auto flex h-14 max-w-4xl items-center justify-between px-6">
          <div className="flex items-center gap-6">
            <div className="flex items-center gap-2.5">
              <VayronMark className="h-6 w-6" />
              <span className="text-sm font-semibold tracking-tight text-foreground">
                VAYRON
              </span>
            </div>
            <nav aria-label="Student Portal Navigation" className="flex items-center gap-1">
              <Link
                to="/student"
                className="rounded-md px-2.5 py-1 text-xs font-medium text-muted-foreground transition-colors hover:text-foreground"
              >
                Current Paper
              </Link>
              <Link
                to="/student/results"
                className="rounded-md bg-muted px-2.5 py-1 text-xs font-medium text-foreground"
              >
                My Results
              </Link>
            </nav>
          </div>
          <div className="flex items-center gap-3 text-xs text-muted-foreground">
            <span>{overview?.student.candidate_code ?? user.username}</span>
            <ThemeToggle />
            <button
              type="button"
              onClick={onLogout}
              className="gp-btn-secondary px-2.5 py-1.5 text-xs cursor-pointer"
            >
              <LogOut className="h-3.5 w-3.5" />
              Sign out
            </button>
          </div>
        </div>
      </header>

      <main className="mx-auto w-full max-w-4xl flex-1 px-6 py-10 space-y-6">
        {dbState !== 'online' && (
          <div className="rounded-lg border border-amber-500/25 bg-amber-500/10 px-4 py-3 text-xs text-amber-700 dark:text-amber-300">
            Examination server is currently syncing ({dbState}).
          </div>
        )}

        <div>
          <h1 className="text-xs font-medium uppercase tracking-wide text-muted-foreground">
            My Results
          </h1>
          <p className="mt-1 text-lg font-semibold tracking-tight text-foreground">
            Official Examination Performance
          </p>
        </div>

        {error && (
          <div className="rounded-xl border border-destructive/30 bg-destructive/5 px-4 py-3 text-xs text-destructive">
            {error}
          </div>
        )}

        {loading ? (
          <div className="h-52 animate-pulse rounded-xl border border-border bg-card" />
        ) : items.length === 0 ? (
          <div className="gp-card p-10 text-center">
            <FileText className="mx-auto h-7 w-7 text-muted-foreground" />
            <p className="mt-3 text-sm font-medium text-foreground">No Examination Records</p>
            <p className="mt-1 text-xs text-muted-foreground">
              You have no examination assignments on file yet.
            </p>
          </div>
        ) : (
          <div className="space-y-6">
            {/* Examination Result Status Cards */}
            <div className="space-y-3">
              {items.map((item) => {
                if (!item.is_published) {
                  return (
                    <div key={item.assignment_id} className="gp-card p-6">
                      <div className="flex flex-wrap items-start justify-between gap-4">
                        <div>
                          <h2 className="text-base font-semibold text-foreground">
                            {item.exam_title}
                          </h2>
                          <p className="mt-0.5 font-mono text-xs text-muted-foreground">
                            {item.exam_code} · Centre {item.centre_code} · Session{' '}
                            {item.session_code}
                          </p>
                        </div>
                        <StatusBadge
                          status={
                            item.availability_status === 'pending_publication'
                              ? 'pending'
                              : 'expired'
                          }
                          label={
                            item.availability_status === 'pending_publication'
                              ? 'Awaiting Result Publication'
                              : 'Not Submitted'
                          }
                        />
                      </div>
                      <div className="mt-4 flex items-start gap-2.5 rounded-lg border border-border bg-muted/40 px-4 py-3 text-xs text-muted-foreground">
                        <Clock className="mt-0.5 h-4 w-4 shrink-0 text-amber-500" />
                        <span>
                          {item.availability_message ??
                            'Results are not yet published. Official scores will appear here once evaluation and publication are completed.'}
                        </span>
                      </div>
                    </div>
                  );
                }

                const isSelected = selectedDetail?.assignment_id === item.assignment_id;
                return (
                  <div
                    key={item.assignment_id}
                    className={`gp-card p-6 transition-colors ${
                      isSelected ? 'ring-1 ring-primary/40' : ''
                    }`}
                  >
                    <div className="flex flex-wrap items-start justify-between gap-4">
                      <div>
                        <div className="flex flex-wrap items-center gap-2">
                          <h2 className="text-base font-semibold text-foreground">
                            {item.exam_title}
                          </h2>
                          <StatusBadge status="success" label="Published" size="sm" />
                        </div>
                        <p className="mt-0.5 font-mono text-xs text-muted-foreground">
                          {item.exam_code} · Paper {item.paper_code ?? '—'} · Published{' '}
                          {formatResultDate(item.published_at)}
                        </p>
                      </div>
                      <div className="flex items-center gap-4">
                        <div className="text-right">
                          <p className="font-mono text-xl font-semibold tabular-nums text-foreground">
                            {item.marks_obtained} / {item.maximum_marks}
                          </p>
                          <p className="font-mono text-xs text-muted-foreground">
                            {item.percentage}% score
                          </p>
                        </div>
                        <Button
                          type="button"
                          variant={isSelected ? 'secondary' : 'outline'}
                          size="sm"
                          onClick={() => void handleSelectExamResult(item.assignment_id)}
                        >
                          {isSelected ? 'Viewing Breakdown' : 'View Report'}
                        </Button>
                      </div>
                    </div>
                  </div>
                );
              })}
            </div>

            {/* Selected Published Detailed Breakdown */}
            {detailLoading && (
              <div className="h-64 animate-pulse rounded-xl border border-border bg-card" />
            )}

            {detailError && (
              <div className="rounded-xl border border-destructive/30 bg-destructive/5 px-4 py-3 text-xs text-destructive">
                {detailError}
              </div>
            )}

            {!detailLoading && selectedDetail && (
              <div className="gp-card p-6 space-y-6">
                <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border pb-4">
                  <div className="flex items-center gap-2.5">
                    <Award className="h-4 w-4 text-primary" />
                    <div>
                      <h3 className="text-sm font-semibold text-foreground">
                        Detailed Performance Report — {selectedDetail.exam_code}
                      </h3>
                      <p className="text-xs text-muted-foreground">
                        Candidate {selectedDetail.student_name} ({selectedDetail.candidate_code}) ·
                        Seat {selectedDetail.seat_number}
                      </p>
                    </div>
                  </div>
                  <span className="font-mono text-[11px] text-muted-foreground">
                    Evaluated {formatResultDate(selectedDetail.evaluated_at)}
                  </span>
                </div>

                {/* Score & Answer Counts */}
                <div className="grid grid-cols-2 gap-3 sm:grid-cols-5">
                  <div className="rounded-xl border border-border bg-muted/30 p-3.5">
                    <p className="text-[11px] text-muted-foreground">Total Score</p>
                    <p className="mt-1 font-mono text-lg font-semibold tabular-nums text-foreground">
                      {selectedDetail.marks_obtained} / {selectedDetail.maximum_marks}
                    </p>
                  </div>
                  <div className="rounded-xl border border-border bg-muted/30 p-3.5">
                    <p className="text-[11px] text-muted-foreground">Percentage</p>
                    <p className="mt-1 font-mono text-lg font-semibold tabular-nums text-foreground">
                      {selectedDetail.percentage}%
                    </p>
                  </div>
                  <div className="rounded-xl border border-border bg-muted/30 p-3.5">
                    <p className="text-[11px] text-muted-foreground">Correct</p>
                    <p className="mt-1 font-mono text-lg font-semibold tabular-nums text-emerald-600 dark:text-emerald-400">
                      {selectedDetail.correct_count}
                    </p>
                  </div>
                  <div className="rounded-xl border border-border bg-muted/30 p-3.5">
                    <p className="text-[11px] text-muted-foreground">Incorrect</p>
                    <p className="mt-1 font-mono text-lg font-semibold tabular-nums text-destructive">
                      {selectedDetail.incorrect_count}
                    </p>
                  </div>
                  <div className="rounded-xl border border-border bg-muted/30 p-3.5">
                    <p className="text-[11px] text-muted-foreground">Unanswered</p>
                    <p className="mt-1 font-mono text-lg font-semibold tabular-nums text-muted-foreground">
                      {selectedDetail.unanswered_count}
                    </p>
                  </div>
                </div>

                {/* Topic-wise Summary */}
                <div className="space-y-2.5">
                  <h4 className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
                    Topic-Wise Summary
                  </h4>
                  <div className="divide-y divide-border rounded-xl border border-border">
                    {selectedDetail.topic_breakdown.map((t) => (
                      <div
                        key={t.topic_id}
                        className="flex flex-wrap items-center justify-between gap-3 px-4 py-3 text-xs"
                      >
                        <div>
                          <span className="font-mono text-muted-foreground mr-2">
                            {t.topic_code}
                          </span>
                          <span className="font-medium text-foreground">{t.topic_name}</span>
                        </div>
                        <div className="flex items-center gap-4 font-mono tabular-nums">
                          <span className="text-emerald-600 dark:text-emerald-400">
                            {t.correct_count} correct
                          </span>
                          <span className="text-destructive">{t.incorrect_count} wrong</span>
                          <span className="text-muted-foreground">{t.unanswered_count} blank</span>
                          <span className="font-semibold text-foreground">
                            {t.marks_obtained}/{t.maximum_marks} ({t.percentage}%)
                          </span>
                        </div>
                      </div>
                    ))}
                  </div>
                </div>

                {/* Policy-Gated Question Breakdown */}
                {selectedDetail.review_policy === 'scores_only' ? (
                  <div className="flex items-start gap-2.5 rounded-xl border border-border bg-muted/30 px-4 py-3.5 text-xs text-muted-foreground">
                    <Lock className="mt-0.5 h-4 w-4 shrink-0" />
                    <span>
                      Detailed question stems and official answer keys are withheld under this
                      examination&apos;s Scores &amp; Topic Summary review policy.
                    </span>
                  </div>
                ) : (
                  <div className="space-y-3">
                    <div className="flex items-center justify-between">
                      <h4 className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
                        Question-Wise Review ({selectedDetail.question_breakdown.length} Items)
                      </h4>
                      <span className="inline-flex items-center gap-1 text-[11px] text-emerald-600 dark:text-emerald-400">
                        <CheckCircle2 className="h-3.5 w-3.5" />
                        Authorized Key Review Enabled
                      </span>
                    </div>

                    <div className="space-y-2.5">
                      {selectedDetail.question_breakdown.map((q) => {
                        const qb = questionBadge(q.status);
                        const opts: Array<{ key: 'A' | 'B' | 'C' | 'D'; text: string }> = [
                          { key: 'A', text: q.option_a },
                          { key: 'B', text: q.option_b },
                          { key: 'C', text: q.option_c },
                          { key: 'D', text: q.option_d },
                        ];
                        return (
                          <div
                            key={`${q.position}-${q.question_id}`}
                            className="rounded-xl border border-border bg-background p-4"
                          >
                            <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                              <div className="flex items-center gap-2">
                                <span className="font-mono font-semibold text-foreground">
                                  Q{q.position}
                                </span>
                                <span className="text-muted-foreground">{q.topic_name}</span>
                              </div>
                              <div className="flex items-center gap-2">
                                <span className="font-mono tabular-nums text-foreground">
                                  {q.marks_awarded}/{q.marks_possible}
                                </span>
                                <StatusBadge status={qb.variant} label={qb.label} size="sm" />
                              </div>
                            </div>
                            <p className="mt-2 text-sm text-foreground">{q.stem}</p>
                            <div className="mt-3 grid grid-cols-1 gap-1.5 sm:grid-cols-2">
                              {opts.map((opt) => {
                                const isSel = q.selected_option === opt.key;
                                const isKey = q.correct_option === opt.key;
                                return (
                                  <div
                                    key={opt.key}
                                    className={`flex items-start justify-between gap-2 rounded-lg border px-3 py-2 text-xs ${
                                      isKey
                                        ? 'border-emerald-500/40 bg-emerald-500/10 text-foreground'
                                        : isSel && !isKey
                                          ? 'border-destructive/40 bg-destructive/10 text-foreground'
                                          : 'border-border bg-card text-muted-foreground'
                                    }`}
                                  >
                                    <span>
                                      <span className="font-mono font-semibold mr-1.5">
                                        {opt.key}.
                                      </span>
                                      {opt.text}
                                    </span>
                                    <span className="shrink-0 text-[10px] font-medium">
                                      {isKey && isSel
                                        ? 'Your Answer (Correct)'
                                        : isKey
                                          ? 'Answer Key'
                                          : isSel
                                            ? 'Your Answer'
                                            : ''}
                                    </span>
                                  </div>
                                );
                              })}
                            </div>
                          </div>
                        );
                      })}
                    </div>
                  </div>
                )}
              </div>
            )}
          </div>
        )}
      </main>
    </div>
  );
}
