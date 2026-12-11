import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { VayronMark } from '../../components/VayronLogo';
import {
  Bookmark,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Clock,
  LogOut,
  ShieldAlert,
} from 'lucide-react';
import { Link, Navigate, Route, Routes, useLocation, useNavigate } from 'react-router-dom';
import { reportLockdownEvent, useExamLockdown } from '../../lib/examLockdown';
import { ExamLockdownControls } from './ExamLockdownControls';
import { studentApi } from '../../api/authClient';
import { StudentResultsView } from './StudentResultsView';
import { ConfirmActionDialog } from '../../components/ConfirmActionDialog';
import { WatermarkOverlay } from '../../components/WatermarkOverlay';
import { StatusBadge, type StatusVariant } from '@/components/ui/status-badge';
import { ThemeToggle } from '@/components/ui/theme-toggle';
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from '@/components/ui/alert-dialog';
import type { DatabaseHealthState } from '../../types/api';
import type {
  AuthenticatedUser,
  StudentExamPayload,
  StudentExamState,
  StudentOverview,
} from '../../types/rbac';

interface StudentPortalAppProps {
  user: AuthenticatedUser;
  dbState: DatabaseHealthState;
  onLogout: () => void;
  onRefreshUser: () => Promise<void>;
}

type QuestionStateKind =
  | 'unvisited'
  | 'answered'
  | 'unanswered'
  | 'marked'
  | 'answered_marked';

function formatCountdown(seconds: number): string {
  const s = Math.max(0, Math.floor(seconds));
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const rem = s % 60;
  return `${String(h).padStart(2, '0')}:${String(m).padStart(2, '0')}:${String(rem).padStart(2, '0')}`;
}

function formatExamDate(iso: string): string {
  const dt = new Date(iso);
  if (Number.isNaN(dt.getTime())) return iso;
  return dt.toLocaleDateString(undefined, {
    weekday: 'short',
    year: 'numeric',
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  });
}

function mapDisplayStatus(state: StudentExamState): {
  label: string;
  variant: StatusVariant;
} {
  switch (state) {
    case 'ASSIGNED':
      return { label: 'Upcoming', variant: 'pending' };
    case 'AWAITING_AUTHORIZATION':
    case 'AUTHORIZED':
      return { label: 'Awaiting Authorization', variant: 'in_review' };
    case 'READY':
      return { label: 'Ready', variant: 'success' };
    case 'IN_PROGRESS':
      return { label: 'In Progress', variant: 'in_progress' };
    case 'SUBMITTED':
      return { label: 'Submitted', variant: 'submitted' };
    case 'EXPIRED':
      return { label: 'Expired', variant: 'expired' };
  }
}

const answersBackupKey = (assignmentId: number) => `gp_stu_answers_${assignmentId}`;

type AnswerBackup = { answers: Record<string, 'A' | 'B' | 'C' | 'D'>; pending: boolean; savedAt: string };

function readAnswerBackup(assignmentId: number): AnswerBackup | null {
  try {
    const raw = localStorage.getItem(answersBackupKey(assignmentId));
    return raw ? (JSON.parse(raw) as AnswerBackup) : null;
  } catch {
    return null;
  }
}

function writeAnswerBackup(assignmentId: number, backup: AnswerBackup) {
  try {
    localStorage.setItem(answersBackupKey(assignmentId), JSON.stringify(backup));
  } catch {
    // storage unavailable
  }
}

function readPersistedSet(key: string): Set<string> {
  try {
    const raw = window.sessionStorage.getItem(key);
    if (!raw) return new Set();
    const parsed = JSON.parse(raw);
    return Array.isArray(parsed) ? new Set(parsed.map(String)) : new Set();
  } catch {
    return new Set();
  }
}

function writePersistedSet(key: string, values: Set<string>): void {
  try {
    window.sessionStorage.setItem(key, JSON.stringify(Array.from(values)));
  } catch {
    // ignore quota errors
  }
}

export function StudentPortalApp({
  user,
  dbState,
  onLogout,
  onRefreshUser,
}: StudentPortalAppProps) {
  void onRefreshUser;

  const navigate = useNavigate();
  const [overview, setOverview] = useState<StudentOverview | null>(null);
  const [overviewLoading, setOverviewLoading] = useState(true);
  const [examData, setExamData] = useState<StudentExamPayload | null>(null);
  const [answers, setAnswers] = useState<Record<string, 'A' | 'B' | 'C' | 'D'>>({});
  const [secondsLeft, setSecondsLeft] = useState<number | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [starting, setStarting] = useState(false);
  const [confirmStartOpen, setConfirmStartOpen] = useState(false);
  const [saving, setSaving] = useState(false);
  const [justSubmitted, setJustSubmitted] = useState<{
    examTitle: string;
    submittedAt: string;
    answeredCount: number;
    totalQuestions: number;
  } | null>(null);

  const serverAnchorRef = useRef<{ expiresMs: number; clockOffsetMs: number } | null>(null);
  const expirySyncedRef = useRef(false);

  const syncServerClock = useCallback((expiresAtIso: string | null, serverTimeIso: string | null) => {
    if (!expiresAtIso || !serverTimeIso) {
      serverAnchorRef.current = null;
      setSecondsLeft(null);
      return;
    }
    const expiresMs = Date.parse(expiresAtIso);
    const serverMs = Date.parse(serverTimeIso);
    if (Number.isNaN(expiresMs) || Number.isNaN(serverMs)) {
      serverAnchorRef.current = null;
      setSecondsLeft(null);
      return;
    }
    const clockOffsetMs = serverMs - Date.now();
    serverAnchorRef.current = { expiresMs, clockOffsetMs };
    expirySyncedRef.current = false;
    setSecondsLeft(Math.max(0, Math.floor((expiresMs - (Date.now() + clockOffsetMs)) / 1000)));
  }, []);

  const loadOverview = useCallback(async () => {
    try {
      const ov = await studentApi.getOverview();
      setOverview(ov);
      if (ov.assignment && ov.assignment.exam_state === 'IN_PROGRESS') {
        syncServerClock(ov.assignment.expires_at, ov.assignment.server_time);
      } else {
        syncServerClock(null, null);
      }
    } catch (err) {
      setActionError(err instanceof Error ? err.message : 'Unable to load current examination.');
    } finally {
      setOverviewLoading(false);
    }
  }, [syncServerClock]);

  const loadExam = useCallback(async () => {
    setActionError(null);
    try {
      const data = await studentApi.getExam();
      setExamData(data);
      const backup = data.exam_state === 'IN_PROGRESS' ? readAnswerBackup(data.assignment_id) : null;
      if (backup?.pending) {
        // Recover answers that were made while offline / before an app restart.
        const merged = { ...(data.responses || {}), ...backup.answers };
        setAnswers(merged);
        void studentApi
          .saveAnswers(merged)
          .then(() => writeAnswerBackup(data.assignment_id, { answers: merged, pending: false, savedAt: new Date().toISOString() }))
          .catch(() => undefined);
      } else {
        setAnswers(data.responses || {});
      }
      if (data.exam_state === 'IN_PROGRESS') {
        syncServerClock(data.expires_at, data.server_time);
      } else {
        syncServerClock(null, null);
      }
    } catch (err) {
      setExamData(null);
      setActionError(err instanceof Error ? err.message : 'Examination is not yet available.');
    }
  }, [syncServerClock]);

  useEffect(() => {
    void loadOverview();
  }, [loadOverview]);

  const activeExamState = examData?.exam_state ?? overview?.assignment?.exam_state;
  useEffect(() => {
    if (activeExamState !== 'IN_PROGRESS') return;
    const handleBeforeUnload = (e: BeforeUnloadEvent) => {
      e.preventDefault();
      e.returnValue = '';
    };
    window.addEventListener('beforeunload', handleBeforeUnload);
    return () => window.removeEventListener('beforeunload', handleBeforeUnload);
  }, [activeExamState]);

  // ---- Phase 3: exam lockdown -------------------------------------------
  const location = useLocation();
  const lockAssignmentId = examData?.assignment_id ?? overview?.assignment?.assignment_id ?? 0;
  const [exitAuthorizedFor, setExitAuthorizedFor] = useState<number | null>(null);
  const lockdownActive =
    activeExamState === 'IN_PROGRESS' && lockAssignmentId !== 0 && exitAuthorizedFor !== lockAssignmentId;
  useExamLockdown(lockdownActive);

  useEffect(() => {
    if (!lockAssignmentId) return;
    const flagKey = `gp_exam_active_${lockAssignmentId}`;
    if (activeExamState === 'IN_PROGRESS') {
      if (sessionStorage.getItem(flagKey) == null && localStorage.getItem(flagKey) != null) {
        // The exam was active when the app last closed (crash / forced quit / restart).
        reportLockdownEvent('app_recovered', 'Exam resumed after application restart');
      }
      localStorage.setItem(flagKey, '1');
      sessionStorage.setItem(flagKey, '1');
    } else if (activeExamState === 'SUBMITTED' || activeExamState === 'EXPIRED') {
      localStorage.removeItem(flagKey);
      sessionStorage.removeItem(flagKey);
    }
  }, [activeExamState, lockAssignmentId]);

  useEffect(() => {
    if (lockdownActive && !location.pathname.startsWith('/student/exam')) {
      navigate('/student/exam', { replace: true });
    }
  }, [lockdownActive, location.pathname, navigate]);

  // Autosave: persist answers 2.5 s after the last change, and retry pending offline saves.
  const answersRef = useRef(answers);
  answersRef.current = answers;
  const lastSavedRef = useRef<string>('');
  useEffect(() => {
    if (activeExamState !== 'IN_PROGRESS') return;
    const snapshot = JSON.stringify(answers);
    if (snapshot === lastSavedRef.current) return;
    const t = window.setTimeout(() => {
      lastSavedRef.current = snapshot;
      void handlePersistAnswers(answersRef.current);
    }, 2500);
    return () => window.clearTimeout(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [answers, activeExamState]);
  useEffect(() => {
    if (activeExamState !== 'IN_PROGRESS' || !lockAssignmentId) return;
    const retry = () => {
      const b = readAnswerBackup(lockAssignmentId);
      if (b?.pending) void handlePersistAnswers(b.answers);
    };
    const id = window.setInterval(retry, 10000);
    window.addEventListener('online', retry);
    return () => {
      window.clearInterval(id);
      window.removeEventListener('online', retry);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeExamState, lockAssignmentId]);

  useEffect(() => {
    if (activeExamState !== 'IN_PROGRESS' || !serverAnchorRef.current) {
      return;
    }
    const tick = () => {
      const anchor = serverAnchorRef.current;
      if (!anchor) return;
      const rem = Math.max(0, Math.floor((anchor.expiresMs - (Date.now() + anchor.clockOffsetMs)) / 1000));
      setSecondsLeft(rem);
      if (rem === 0 && !expirySyncedRef.current) {
        expirySyncedRef.current = true;
        void Promise.all([loadOverview(), loadExam()]);
      }
    };
    tick();
    const id = window.setInterval(tick, 1000);
    return () => window.clearInterval(id);
  }, [activeExamState, loadExam, loadOverview]);

  async function handleAttemptExam() {
    const assign = overview?.assignment;
    if (!assign) return;
    setActionError(null);

    if (assign.exam_state === 'IN_PROGRESS') {
      await loadExam();
      navigate('/student/exam');
      return;
    }

    if (assign.exam_state !== 'READY') {
      return;
    }

    setConfirmStartOpen(true);
  }

  async function executeStartExam() {
    setStarting(true);
    try {
      const started = await studentApi.startExam();
      syncServerClock(started.expires_at, started.server_time);
      await Promise.all([loadExam(), loadOverview()]);
      navigate('/student/exam');
    } catch (err) {
      setActionError(err instanceof Error ? err.message : 'Unable to start examination.');
      await loadOverview();
    } finally {
      setStarting(false);
    }
  }

  async function handlePersistAnswers(
    nextResponses: Record<string, 'A' | 'B' | 'C' | 'D'>,
    questionTimings?: Record<string, number>,
  ) {
    setSaving(true);
    const backupId = examData?.assignment_id ?? overview?.assignment?.assignment_id ?? 0;
    if (backupId) {
      writeAnswerBackup(backupId, { answers: nextResponses, pending: true, savedAt: new Date().toISOString() });
    }
    try {
      await studentApi.saveAnswers(nextResponses, questionTimings);
      if (backupId) {
        writeAnswerBackup(backupId, { answers: nextResponses, pending: false, savedAt: new Date().toISOString() });
      }
      setActionError(null);
    } catch (err) {
      const offline = err instanceof Error && /failed to fetch|network/i.test(err.message);
      if (offline) {
        setActionError('Connection lost — answers are kept on this computer and will sync automatically.');
        return;
      }
      setActionError(err instanceof Error ? err.message : 'Unable to save responses.');
      await Promise.all([loadOverview(), loadExam()]);
    } finally {
      setSaving(false);
    }
  }

  async function handleConfirmSubmit(
    finalResponses: Record<string, 'A' | 'B' | 'C' | 'D'>,
    questionTimings?: Record<string, number>,
  ) {
    setSaving(true);
    setActionError(null);
    try {
      const res = await studentApi.submitExam(finalResponses, questionTimings);
      setJustSubmitted({
        examTitle: examData?.exam_title ?? overview?.assignment?.exam_title ?? 'Examination',
        submittedAt: res.submitted_at,
        answeredCount: res.answered_count,
        totalQuestions: examData?.questions.length ?? overview?.assignment?.total_questions ?? 90,
      });
      await Promise.all([loadOverview(), loadExam()]);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : 'Submission failed.');
      await Promise.all([loadOverview(), loadExam()]);
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="min-h-screen bg-background text-foreground">
      <Routes>
        <Route index element={<Navigate to="/student/overview" replace />} />
        <Route
          path="overview"
          element={
            <StudentLandingPage
              user={user}
              dbState={dbState}
              overview={overview}
              loading={overviewLoading}
              starting={starting}
              error={actionError}
              onAttempt={() => void handleAttemptExam()}
              onLogout={onLogout}
            />
          }
        />
        <Route
          path="exam"
          element={
            <StudentExamWorkspace
              overview={overview}
              examData={examData}
              answers={answers}
              secondsLeft={secondsLeft}
              saving={saving}
              error={actionError}
              justSubmitted={justSubmitted}
              onLoad={() => void Promise.all([loadOverview(), loadExam()])}
              onSetAnswers={setAnswers}
              onPersistAnswers={handlePersistAnswers}
              onConfirmSubmit={handleConfirmSubmit}
              onBackToCurrentPaper={() => {
                setJustSubmitted(null);
                navigate('/student/overview');
              }}
            />
          }
        />
        <Route
          path="results"
          element={
            <StudentResultsView
              user={user}
              dbState={dbState}
              overview={overview}
              onLogout={onLogout}
            />
          }
        />
        <Route path="*" element={<Navigate to="/student/overview" replace />} />
      </Routes>

      {lockdownActive && (
        <ExamLockdownControls
          onAuthorized={(by) => {
            setExitAuthorizedFor(lockAssignmentId);
            setActionError(`Exam lockdown released by ${by}. Answers remain saved.`);
            navigate('/student/overview');
          }}
        />
      )}

      <ConfirmActionDialog
        open={confirmStartOpen}
        onOpenChange={setConfirmStartOpen}
        title="Start your examination?"
        description={
          overview?.assignment
            ? `You are about to start ${overview.assignment.exam_title}. Once confirmed, the ${overview.assignment.duration_minutes}-minute server-authoritative countdown begins immediately.`
            : ''
        }
        confirmLabel="Begin Examination"
        busy={starting}
        onConfirm={executeStartExam}
      />
    </div>
  );
}

function StudentLandingPage({
  user,
  dbState,
  overview,
  loading,
  starting,
  error,
  onAttempt,
  onLogout,
}: {
  user: AuthenticatedUser;
  dbState: DatabaseHealthState;
  overview: StudentOverview | null;
  loading: boolean;
  starting: boolean;
  error: string | null;
  onAttempt: () => void;
  onLogout: () => void;
}) {
  const assign = overview?.assignment ?? null;
  const statusInfo = assign ? mapDisplayStatus(assign.exam_state) : null;
  const canAttempt =
    assign !== null && (assign.exam_state === 'READY' || assign.exam_state === 'IN_PROGRESS');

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
                to="/student/overview"
                className="rounded-md bg-muted px-2.5 py-1 text-xs font-medium text-foreground"
              >
                Current Paper
              </Link>
              <Link
                to="/student/results"
                className="rounded-md px-2.5 py-1 text-xs font-medium text-muted-foreground transition-colors hover:text-foreground"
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

      <main className="mx-auto flex w-full max-w-[600px] flex-1 flex-col justify-center px-6 py-12">
        {dbState !== 'online' && (
          <div className="mb-6 rounded-lg border border-amber-500/25 bg-amber-500/10 px-4 py-3 text-xs text-amber-700 dark:text-amber-300">
            Examination server is currently syncing ({dbState}).
          </div>
        )}

        <section aria-labelledby="current-paper-heading">
          <h1
            id="current-paper-heading"
            className="mb-4 text-xs font-medium tracking-wide text-muted-foreground uppercase"
          >
            Current Paper
          </h1>

          {loading ? (
            <div className="h-56 animate-pulse rounded-xl border border-border bg-card" />
          ) : !assign ? (
            <div className="rounded-xl border border-border bg-card p-10 text-center">
              <p className="text-sm font-medium text-foreground">No examination assigned</p>
              <p className="mt-1.5 text-xs text-muted-foreground">
                No active examination is currently scheduled for your candidate account.
              </p>
            </div>
          ) : (
            <div className="gp-card p-8">
              <div className="flex flex-wrap items-start justify-between gap-4 border-b border-border pb-6">
                <div className="space-y-1">
                  <h2 className="text-xl font-semibold tracking-tight text-foreground">
                    {assign.exam_title}
                  </h2>
                  <p className="font-mono text-xs text-muted-foreground">{assign.exam_code}</p>
                </div>
                {statusInfo && (
                  <StatusBadge
                    status={statusInfo.variant}
                    label={statusInfo.label}
                  />
                )}
              </div>

              <dl className="grid grid-cols-1 gap-5 py-6 text-sm sm:grid-cols-2">
                <div>
                  <dt className="text-xs text-muted-foreground">Examination date</dt>
                  <dd className="mt-1 font-medium text-foreground">
                    {formatExamDate(assign.scheduled_start)}
                  </dd>
                </div>
                <div>
                  <dt className="text-xs text-muted-foreground">Duration</dt>
                  <dd className="mt-1 font-medium text-foreground tabular-nums">
                    {assign.duration_minutes} minutes
                  </dd>
                </div>
              </dl>

              {error && (
                <div className="mb-5 rounded-md border border-destructive/30 bg-destructive/10 px-3.5 py-2.5 text-xs text-destructive">
                  {error}
                </div>
              )}

              <div className="pt-1">
                {assign.exam_state === 'SUBMITTED' ? (
                  <div className="flex items-center gap-2 rounded-lg border border-emerald-500/25 bg-emerald-500/10 px-4 py-3 text-xs font-medium text-emerald-700 dark:text-emerald-300">
                    <CheckCircle2 className="h-4 w-4 shrink-0" />
                    <span>
                      Submitted
                      {assign.submitted_at
                        ? ` on ${new Date(assign.submitted_at).toLocaleString()}`
                        : ''}
                    </span>
                  </div>
                ) : assign.exam_state === 'EXPIRED' ? (
                  <div className="flex items-center gap-2 rounded-lg border border-destructive/30 bg-destructive/10 px-4 py-3 text-xs font-medium text-destructive">
                    <ShieldAlert className="h-4 w-4 shrink-0" />
                    <span>Examination window has expired.</span>
                  </div>
                ) : (
                  <div className="space-y-3">
                    <button
                      type="button"
                      disabled={!canAttempt || starting}
                      onClick={onAttempt}
                      className={`w-full rounded-lg px-5 py-3 text-sm font-medium transition-colors ${
                        canAttempt
                          ? 'bg-primary text-primary-foreground hover:opacity-90 cursor-pointer'
                          : 'bg-muted text-muted-foreground cursor-not-allowed'
                      }`}
                    >
                      {starting
                        ? 'Starting Examination...'
                        : assign.exam_state === 'IN_PROGRESS'
                          ? 'Resume Attempt'
                          : 'Attempt Exam'}
                    </button>
                    {!canAttempt && (
                      <p className="text-center text-xs text-muted-foreground">
                        {assign.exam_state === 'AUTHORIZED'
                          ? 'Authorization is complete. The examination will unlock at the scheduled start time.'
                          : 'The examination paper is awaiting release authorization.'}
                      </p>
                    )}
                  </div>
                )}
              </div>
            </div>
          )}
        </section>
      </main>
    </div>
  );
}

function StudentExamWorkspace({
  overview,
  examData,
  answers,
  secondsLeft,
  saving,
  error,
  justSubmitted,
  onLoad,
  onSetAnswers,
  onPersistAnswers,
  onConfirmSubmit,
  onBackToCurrentPaper,
}: {
  overview: StudentOverview | null;
  examData: StudentExamPayload | null;
  answers: Record<string, 'A' | 'B' | 'C' | 'D'>;
  secondsLeft: number | null;
  saving: boolean;
  error: string | null;
  justSubmitted: {
    examTitle: string;
    submittedAt: string;
    answeredCount: number;
    totalQuestions: number;
  } | null;
  onLoad: () => void;
  onSetAnswers: React.Dispatch<React.SetStateAction<Record<string, 'A' | 'B' | 'C' | 'D'>>>;
  onPersistAnswers: (next: Record<string, 'A' | 'B' | 'C' | 'D'>, timings?: Record<string, number>) => Promise<void>;
  onConfirmSubmit: (finalResponses: Record<string, 'A' | 'B' | 'C' | 'D'>, timings?: Record<string, number>) => Promise<void>;
  onBackToCurrentPaper: () => void;
}) {
  const assignId = examData?.assignment_id ?? overview?.assignment?.assignment_id ?? 0;
  const visitedKey = `gp_stu_visited_${assignId}`;
  const markedKey = `gp_stu_marked_${assignId}`;

  const [currentIdx, setCurrentIdx] = useState(0);
  const [visited, setVisited] = useState<Set<string>>(() =>
    assignId ? readPersistedSet(visitedKey) : new Set(['1']),
  );
  const [markedForReview, setMarkedForReview] = useState<Set<string>>(() =>
    assignId ? readPersistedSet(markedKey) : new Set(),
  );
  const [showSubmitModal, setShowSubmitModal] = useState(false);
  const timingsRef = useRef<Record<string, number>>({});
  const lastViewRef = useRef<{ pos: string; startedAtMs: number } | null>(null);

  const flushActiveTiming = useCallback(() => {
    const cur = lastViewRef.current;
    if (!cur) return {};
    const deltaSec = Math.max(0.1, (Date.now() - cur.startedAtMs) / 1000);
    timingsRef.current[cur.pos] = Number(((timingsRef.current[cur.pos] ?? 0) + deltaSec).toFixed(2));
    cur.startedAtMs = Date.now();
    return { ...timingsRef.current };
  }, []);

  useEffect(() => {
    if (!examData && !error) {
      onLoad();
    }
  }, [examData, error, onLoad]);

  // Reload persisted palette metadata once assignment ID is known
  useEffect(() => {
    if (!assignId) return;
    const savedVisited = readPersistedSet(visitedKey);
    if (savedVisited.size === 0) {
      savedVisited.add('1');
      writePersistedSet(visitedKey, savedVisited);
    }
    setVisited(savedVisited);
    setMarkedForReview(readPersistedSet(markedKey));
  }, [assignId, visitedKey, markedKey]);

  const markVisited = useCallback(
    (posStr: string) => {
      setVisited((prev) => {
        if (prev.has(posStr)) return prev;
        const next = new Set(prev);
        next.add(posStr);
        if (assignId) writePersistedSet(visitedKey, next);
        return next;
      });
    },
    [assignId, visitedKey],
  );

  // Guard: never render workspace content unless actively IN_PROGRESS (or finalized receipt)
  const effectiveState = examData?.exam_state ?? overview?.assignment?.exam_state;

  const questions = examData?.questions ?? [];
  const activeQuestion = questions[currentIdx] ?? null;

  useEffect(() => {
    if (activeQuestion) {
      flushActiveTiming();
      const posStr = String(activeQuestion.position);
      lastViewRef.current = { pos: posStr, startedAtMs: Date.now() };
      markVisited(posStr);
    }
  }, [activeQuestion, flushActiveTiming, markVisited]);

  const counts = useMemo(() => {
    const total = questions.length;
    let answered = 0;
    let marked = 0;
    for (const q of questions) {
      const k = String(q.position);
      if (answers[k]) answered += 1;
      if (markedForReview.has(k)) marked += 1;
    }
    return {
      total,
      answered,
      unanswered: Math.max(0, total - answered),
      marked,
    };
  }, [answers, markedForReview, questions]);

  if (justSubmitted) {
    return (
      <div className="flex min-h-screen items-center justify-center px-6">
        <div className="gp-card w-full max-w-md p-8 text-center">
          <CheckCircle2 className="mx-auto h-10 w-10 text-emerald-600 dark:text-emerald-400" />
          <h1 className="mt-4 text-lg font-semibold text-foreground">Examination Submitted</h1>
          <p className="mt-1 text-xs text-muted-foreground">{justSubmitted.examTitle}</p>
          <dl className="mt-6 grid grid-cols-2 gap-4 rounded-lg border border-border bg-muted/60 p-4 text-xs">
            <div>
              <dt className="text-muted-foreground">Answered</dt>
              <dd className="mt-1 font-mono text-sm font-semibold text-foreground">
                {justSubmitted.answeredCount} / {justSubmitted.totalQuestions}
              </dd>
            </div>
            <div>
              <dt className="text-muted-foreground">Submitted at</dt>
              <dd className="mt-1 font-medium text-foreground">
                {new Date(justSubmitted.submittedAt).toLocaleTimeString()}
              </dd>
            </div>
          </dl>
          <button
            type="button"
            onClick={onBackToCurrentPaper}
            className="gp-btn-primary mt-6 w-full px-4 py-2.5 text-xs cursor-pointer"
          >
            Back to Current Paper
          </button>
        </div>
      </div>
    );
  }

  if (
    effectiveState === 'ASSIGNED' ||
    effectiveState === 'AWAITING_AUTHORIZATION' ||
    effectiveState === 'AUTHORIZED' ||
    effectiveState === 'READY'
  ) {
    return (
      <div className="flex min-h-screen items-center justify-center px-6">
        <div className="gp-card w-full max-w-md p-8 text-center">
          <h1 className="text-base font-semibold text-foreground">Examination Not Started</h1>
          <p className="mt-2 text-xs text-muted-foreground">
            Return to Current Paper to check availability and begin your examination.
          </p>
          <button
            type="button"
            onClick={onBackToCurrentPaper}
            className="gp-btn-primary mt-6 px-4 py-2 text-xs cursor-pointer"
          >
            Go to Current Paper
          </button>
        </div>
      </div>
    );
  }

  if (error && !examData) {
    return (
      <div className="flex min-h-screen items-center justify-center px-6">
        <div className="gp-card w-full max-w-md p-8 text-center">
          <p className="text-sm font-medium text-foreground">Unable to Open Examination</p>
          <p className="mt-2 text-xs text-destructive">{error}</p>
          <button
            type="button"
            onClick={onBackToCurrentPaper}
            className="gp-btn-secondary mt-6 px-4 py-2 text-xs cursor-pointer"
          >
            Return to Current Paper
          </button>
        </div>
      </div>
    );
  }

  if (!examData) {
    return (
      <div className="mx-auto max-w-6xl px-6 py-12">
        <div className="h-96 animate-pulse rounded-xl border border-border bg-card" />
      </div>
    );
  }

  if (examData.exam_state === 'SUBMITTED' || examData.exam_state === 'EXPIRED') {
    const isSubmitted = examData.exam_state === 'SUBMITTED';
    return (
      <div className="flex min-h-screen items-center justify-center px-6">
        <div className="gp-card w-full max-w-md p-8 text-center">
          {isSubmitted ? (
            <CheckCircle2 className="mx-auto h-10 w-10 text-emerald-600 dark:text-emerald-400" />
          ) : (
            <ShieldAlert className="mx-auto h-10 w-10 text-destructive" />
          )}
          <h1 className="mt-4 text-lg font-semibold text-foreground">
            {isSubmitted ? 'Examination Submitted' : 'Examination Expired'}
          </h1>
          <p className="mt-1 text-xs text-muted-foreground">{examData.exam_title}</p>
          <p className="mt-3 text-xs text-muted-foreground">
            Recorded {Object.keys(answers).length} response(s).
          </p>
          <button
            type="button"
            onClick={onBackToCurrentPaper}
            className="gp-btn-secondary mt-6 px-4 py-2 text-xs cursor-pointer"
          >
            Back to Current Paper
          </button>
        </div>
      </div>
    );
  }

  function getQuestionState(posStr: string): QuestionStateKind {
    const isAnswered = Boolean(answers[posStr]);
    const isMarked = markedForReview.has(posStr);
    const isVisited = visited.has(posStr);
    if (isAnswered && isMarked) return 'answered_marked';
    if (isMarked) return 'marked';
    if (isAnswered) return 'answered';
    if (isVisited) return 'unanswered';
    return 'unvisited';
  }

  function selectOption(posStr: string, opt: 'A' | 'B' | 'C' | 'D') {
    const next = { ...answers, [posStr]: opt };
    onSetAnswers(next);
  }

  function toggleMarkForReview(posStr: string) {
    setMarkedForReview((prev) => {
      const next = new Set(prev);
      if (next.has(posStr)) {
        next.delete(posStr);
      } else {
        next.add(posStr);
      }
      if (assignId) writePersistedSet(markedKey, next);
      return next;
    });
  }

  async function handleSaveAndNext() {
    const tSnapshot = flushActiveTiming();
    await onPersistAnswers(answers, tSnapshot);
    if (currentIdx < questions.length - 1) {
      setCurrentIdx((idx) => idx + 1);
    }
  }

  function handlePrevious() {
    if (currentIdx > 0) {
      setCurrentIdx((idx) => idx - 1);
    }
  }

  const posKey = activeQuestion ? String(activeQuestion.position) : '';
  const selectedOpt = posKey ? answers[posKey] : undefined;
  const isCurrentMarked = posKey ? markedForReview.has(posKey) : false;

  return (
    <div className="relative flex min-h-screen flex-col bg-background text-foreground">
      <WatermarkOverlay watermark={examData.watermark} />
      {/* Top Bar */}
      <header className="sticky top-0 z-20 border-b border-border bg-card">
        <div className="mx-auto flex h-16 max-w-7xl items-center justify-between gap-4 px-6">
          <div className="min-w-0">
            <h1 className="truncate text-sm font-semibold text-foreground">{examData.exam_title}</h1>
            <p className="font-mono text-[11px] text-muted-foreground">{examData.exam_code}</p>
          </div>

          <div className="flex items-center gap-3">
            {secondsLeft !== null && (
              <div
                className={`inline-flex items-center gap-2 rounded-lg border px-3.5 py-1.5 font-mono text-sm font-semibold tabular-nums ${
                  secondsLeft <= 300
                    ? 'border-destructive/40 bg-destructive/10 text-destructive'
                    : 'border-border bg-muted text-foreground'
                }`}
                aria-label="Remaining examination time"
              >
                <Clock className="h-4 w-4 text-foreground" />
                <span>{formatCountdown(secondsLeft)}</span>
              </div>
            )}
            <ThemeToggle />
            <button
              type="button"
              onClick={() => setShowSubmitModal(true)}
              className="gp-btn-primary px-4 py-2 text-xs cursor-pointer"
            >
              Submit Exam
            </button>
          </div>
        </div>
      </header>

      {/* Main CBT Workspace */}
      <main className="mx-auto grid w-full max-w-7xl flex-1 grid-cols-1 gap-6 px-6 py-6 lg:grid-cols-12">
        {/* Question Area */}
        <section className="gp-card flex flex-col justify-between p-6 lg:col-span-8 xl:col-span-9">
          {activeQuestion ? (
            <div>
              <div className="flex items-center justify-between border-b border-border pb-4">
                <span className="font-mono text-xs font-semibold text-foreground">
                  Question {activeQuestion.position} of {questions.length}
                </span>
                <span className="text-xs text-muted-foreground">
                  {activeQuestion.marks} {activeQuestion.marks === 1 ? 'mark' : 'marks'}
                </span>
              </div>

              <div className="py-6">
                <p className="max-w-3xl text-base leading-relaxed font-medium text-foreground">
                  {activeQuestion.stem}
                </p>

                <div className="mt-6 space-y-3" role="radiogroup" aria-label={`Question ${activeQuestion.position} options`}>
                  {(
                    [
                      ['A', activeQuestion.option_a],
                      ['B', activeQuestion.option_b],
                      ['C', activeQuestion.option_c],
                      ['D', activeQuestion.option_d],
                    ] as Array<['A' | 'B' | 'C' | 'D', string]>
                  ).map(([letter, text]) => {
                    const isSelected = selectedOpt === letter;
                    return (
                      <button
                        key={letter}
                        type="button"
                        role="radio"
                        aria-checked={isSelected}
                        onClick={() => selectOption(posKey, letter)}
                        className={`flex w-full items-start gap-3.5 rounded-lg border px-4 py-3.5 text-left text-sm transition-colors cursor-pointer ${
                          isSelected
                            ? 'border-primary bg-accent text-accent-foreground'
                            : 'border-border bg-card text-foreground hover:bg-muted/60'
                        }`}
                      >
                        <span
                          className={`mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-md border font-mono text-xs font-semibold ${
                            isSelected
                              ? 'border-primary bg-primary text-primary-foreground'
                              : 'border-input bg-muted text-muted-foreground'
                          }`}
                        >
                          {letter}
                        </span>
                        <span className="leading-relaxed">{text}</span>
                      </button>
                    );
                  })}
                </div>
              </div>
            </div>
          ) : (
            <p className="py-12 text-center text-sm text-muted-foreground">No questions loaded.</p>
          )}

          {/* Bottom Controls */}
          <div className="flex flex-wrap items-center justify-between gap-3 border-t border-border pt-5">
            <button
              type="button"
              disabled={currentIdx === 0}
              onClick={handlePrevious}
              className="gp-btn-secondary px-4 py-2 text-xs cursor-pointer"
            >
              <ChevronLeft className="h-3.5 w-3.5" />
              Previous
            </button>

            <div className="flex flex-wrap items-center gap-2.5">
              {activeQuestion && (
                <button
                  type="button"
                  onClick={() => toggleMarkForReview(posKey)}
                  className={`inline-flex items-center gap-1.5 rounded-lg border px-4 py-2 text-xs font-medium cursor-pointer ${
                    isCurrentMarked
                      ? 'border-violet-500/40 bg-violet-500/15 text-violet-700 dark:text-violet-300'
                      : 'border-border bg-card text-foreground hover:bg-accent'
                  }`}
                >
                  <Bookmark className="h-3.5 w-3.5" />
                  {isCurrentMarked ? 'Marked for Review' : 'Mark for Review'}
                </button>
              )}

              <button
                type="button"
                disabled={saving}
                onClick={() => void handleSaveAndNext()}
                className="gp-btn-primary px-5 py-2 text-xs cursor-pointer"
              >
                {saving
                  ? 'Saving...'
                  : currentIdx < questions.length - 1
                    ? 'Save & Next'
                    : 'Save Response'}
                {currentIdx < questions.length - 1 && <ChevronRight className="h-3.5 w-3.5" />}
              </button>
            </div>
          </div>
        </section>

        {/* Right Question Navigation Palette */}
        <aside className="gp-card flex flex-col justify-between p-5 lg:col-span-4 xl:col-span-3">
          <div>
            <div className="mb-3 flex items-center justify-between">
              <h2 className="text-xs font-semibold text-foreground">Question Palette</h2>
              <span className="font-mono text-[11px] text-muted-foreground">
                {counts.answered}/{counts.total} answered
              </span>
            </div>

            <div className="grid grid-cols-6 gap-1.5 sm:grid-cols-9 lg:grid-cols-6">
              {questions.map((q, idx) => {
                const k = String(q.position);
                const state = getQuestionState(k);
                const isActive = idx === currentIdx;

                let cellStyle =
                  'border-border bg-muted text-muted-foreground hover:bg-accent';
                if (state === 'unanswered') {
                  cellStyle = 'border-destructive/35 bg-destructive/10 text-destructive hover:bg-destructive/15';
                } else if (state === 'answered') {
                  cellStyle =
                    'border-emerald-500/40 bg-emerald-500/15 text-emerald-700 dark:text-emerald-300 hover:bg-emerald-500/20';
                } else if (state === 'marked') {
                  cellStyle =
                    'border-violet-500/40 bg-violet-500/15 text-violet-700 dark:text-violet-300 hover:bg-violet-500/20';
                } else if (state === 'answered_marked') {
                  cellStyle =
                    'border-violet-600 bg-violet-600 text-white hover:bg-violet-700';
                }

                return (
                  <button
                    key={q.position}
                    type="button"
                    onClick={() => setCurrentIdx(idx)}
                    aria-label={`Question ${q.position}`}
                    className={`relative flex h-8 items-center justify-center rounded-md border font-mono text-xs font-medium transition-colors cursor-pointer ${cellStyle} ${
                      isActive ? 'ring-2 ring-ring ring-offset-1 ring-offset-background' : ''
                    }`}
                  >
                    {q.position}
                    {state === 'answered_marked' && (
                      <span
                        className="absolute -top-0.5 -right-0.5 h-2 w-2 rounded-full bg-emerald-400 ring-1 ring-background"
                        aria-hidden="true"
                      />
                    )}
                  </button>
                );
              })}
            </div>
          </div>

          {/* Compact Legend */}
          <div className="mt-6 border-t border-border pt-4">
            <div className="grid grid-cols-1 gap-2 text-[11px] text-muted-foreground">
              <div className="flex items-center gap-2">
                <span className="h-3 w-3 rounded border border-border bg-muted" />
                <span>Unvisited</span>
              </div>
              <div className="flex items-center gap-2">
                <span className="h-3 w-3 rounded border border-emerald-500/40 bg-emerald-500/15" />
                <span>Answered</span>
              </div>
              <div className="flex items-center gap-2">
                <span className="h-3 w-3 rounded border border-destructive/35 bg-destructive/10" />
                <span>Unanswered</span>
              </div>
              <div className="flex items-center gap-2">
                <span className="h-3 w-3 rounded border border-violet-500/40 bg-violet-500/15" />
                <span>Marked for Review</span>
              </div>
              <div className="flex items-center gap-2">
                <span className="relative h-3 w-3 rounded border border-violet-600 bg-violet-600">
                  <span className="absolute -top-0.5 -right-0.5 h-1.5 w-1.5 rounded-full bg-emerald-400" />
                </span>
                <span>Answered and Marked for Review</span>
              </div>
            </div>
          </div>
        </aside>
      </main>

      {/* Submit Confirmation Dialog */}
      <AlertDialog
        open={showSubmitModal}
        onOpenChange={(open) => !saving && setShowSubmitModal(open)}
      >
        <AlertDialogContent className="max-w-md">
          <AlertDialogHeader>
            <AlertDialogTitle>Submit your examination?</AlertDialogTitle>
            <AlertDialogDescription>
              Review your answered and unanswered questions before final submission. This action cannot be undone.
            </AlertDialogDescription>
          </AlertDialogHeader>

          <dl className="grid grid-cols-3 gap-3 rounded-lg border border-border bg-muted/60 p-4 text-center text-xs">
            <div>
              <dt className="text-muted-foreground">Answered</dt>
              <dd className="mt-1 font-mono text-base font-semibold text-emerald-600 dark:text-emerald-400">
                {counts.answered}
              </dd>
            </div>
            <div>
              <dt className="text-muted-foreground">Unanswered</dt>
              <dd className="mt-1 font-mono text-base font-semibold text-foreground">
                {counts.unanswered}
              </dd>
            </div>
            <div>
              <dt className="text-muted-foreground">Marked</dt>
              <dd className="mt-1 font-mono text-base font-semibold text-violet-600 dark:text-violet-400">
                {counts.marked}
              </dd>
            </div>
          </dl>

          {error && (
            <div className="rounded-md border border-destructive/30 bg-destructive/10 px-3 py-2 text-xs text-destructive">
              {error}
            </div>
          )}

          <AlertDialogFooter>
            <AlertDialogCancel disabled={saving}>
              Return to Examination
            </AlertDialogCancel>
            <AlertDialogAction
              disabled={saving}
              onClick={(e) => {
                e.preventDefault();
                if (saving) return;
                const tSnapshot = flushActiveTiming();
                void onConfirmSubmit(answers, tSnapshot).then(() => setShowSubmitModal(false));
              }}
            >
              {saving ? 'Submitting...' : 'Confirm Submission'}
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  );
}
